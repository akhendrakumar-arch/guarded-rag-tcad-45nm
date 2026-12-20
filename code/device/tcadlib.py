"""Revision R1 TCAD runner: fills deck templates, runs Sentaurus, extracts metrics; every knob is explicit.
The deck templates are not included because they are adapted from a Synopsys example (see README)."""
import json, math, os, re, subprocess, sys, time, hashlib
from pathlib import Path
P=Path("/home/student/Documents/tcad/qwen_gpdk45_tcad_starter"); R=Path("/home/student/Documents/tcad/revision_R1")
DECKS=Path(os.environ.get("TCAD_DECK_DIR",Path(__file__).resolve().parent/"local_decks"))
sys.path[:0]=[str(P/"ai"),str(P/"validators")]
import compare_tcad_gpdk45 as cmp
TGT=json.loads((P/"technology/gpdk45_targets.json").read_text())
CRIT=1e-8/0.045
NM=dict(dop=3.0e18,tox=0.05,poly=18.,ldd_e=10.,sd_e=5.,ldd_dose=1e14,sd_dose=1e15,tilt=None,anneal="1s1000",spacer=20.,sx=1.,sy=1.,gas="O2")
PM=dict(dop=1.15e18,tox=0.05,poly=80.,ldd_e=1.,sd_e=1.,ldd_dose=1e14,sd_dose=1e15,tilt=7,anneal="rta900",spacer=20.,sx=1.,sy=1.,gas="O2")
def fill(name,**v):
    """Fill [[NAME]] fields of a deck template from DECKS. The templates are not distributed (see README)."""
    f=DECKS/name
    if not f.exists(): raise FileNotFoundError(f"{f}: supply your own Sentaurus deck template (see README, 'Simulation decks')")
    return re.sub(r"\[\[(\w+)\]\]",lambda m:str(v[m[1]]),f.read_bytes().decode())
def deck(dev,k):
    n=dev=="nmos"; sx,sy=k["sx"],k["sy"]; body="Boron" if n else "Phosphorus"
    pol=k["poly"]/1000; etch=pol*1.2 if k["poly"]<40 else pol+0.01; sp=k["spacer"]/1000
    return fill("sprocess.tpl",DX_TOP=f"{0.01*sx:.9g}",DX_MID=f"{0.02*sx:.9g}",DX_BOTTOM=f"{0.2*sx:.9g}",DY_CENTRE=f"{0.1*sy:.9g}",DY_EDGE=f"{0.05*sy:.9g}",DY_RIGHT=f"{0.045*(1 if n else sy):.9g}",
        BODY=body,DOPANT="Arsenic" if n else "Boron",DOPING=f"{k['dop']:.6g}",OXIDATION_MIN=f"{k['tox']:.6g}",GAS=k["gas"],
        GATE_UM=f"{pol:.6g}",GATE_ETCH_UM=f"{etch:.6g}",GATE_CONTACT_X=f"{-0.5*pol:.6g}",SPACER_UM=f"{sp:.6g}",SPACER_ETCH_UM=f"{sp*0.35/0.30:.9g}",
        LDD_DOSE=f"{k['ldd_dose']:.6g}",LDD_KEV=f"{k['ldd_e']:g}",SD_DOSE=f"{k['sd_dose']:.6g}",SD_KEV=f"{k['sd_e']:g}",
        TILT=fill("tilt.tpl",TILT_DEG=f"{k['tilt']:g}") if k["tilt"] is not None else "",
        NATIVE=fill("native_oxide.tpl",NATIVE_CM=f"{k['native']*1e-7:.6g}") if k.get("native") else "",
        HALO=fill("halo.tpl",BODY=body,HALO_DOSE=f"{k['halo_dose']:.6g}",HALO_KEV=f"{k['halo_e']:g}") if k.get("halo_dose") else "",
        ANNEAL=fill(f"anneal_{k['anneal']}.tpl"))
def sdeck(dev,tag,vd,step=0.05,vdd=1.1,phys="EffectiveIntrinsicDensity(OldSlotboom)",mob="PhuMob HighFieldSaturation Enormal",sil="",T=None,tdr="dev_fps.tdr",gate=""):
    s=1 if dev=="nmos" else -1; T=f" Temperature={T}" if T else ""
    return fill("sdevice_idvg.tpl",GRID=tdr,TAG=tag,GATE_OPTIONS=gate,PHYSICS=phys,TEMPERATURE=T,MOBILITY=mob,SILICON_OPTIONS=sil,
        VD=f"{s*vd:g}",VG=f"{s*vdd:g}",MAXSTEP=f"{step/vdd if step!=0.05 else 0.05:g}")
def sh(cmd,cwd):
    for a in range(5):
        r=subprocess.run(["tcsh","-c",f"source /home/install/synopsys.cshrc >& /dev/null; {cmd}"],cwd=cwd,capture_output=True,text=True,timeout=7200)
        o=r.stdout+r.stderr
        if r.returncode==0 or not re.search("FlexNet|icens",o): break
        time.sleep(20*(a+1))
    if r.returncode: (Path(cwd)/"FAIL.txt").write_text(cmd+"\n"+o[-3000:])
    return r.returncode
def logcross(c,t):
    for (a,i),(b,j) in zip(c,c[1:]):
        if 0<i<=t<=j and j>i: return a+(b-a)*math.log(t/i)/math.log(j/i)
def curve(p): return sorted((abs(v),i) for v,i in cmp.curve(p))
def metrics(dev,lin,sat,vdd=1.1):
    s=1 if dev=="nmos" else -1; m={"ion":sat[-1][1],"ioff":sat[0][1],"dyn_range":sat[-1][1]/max(sat[0][1],1e-30)}
    try:
        vl,vh=cmp.crossing(lin,CRIT),cmp.crossing(sat,CRIT); m.update(vth=s*vh,dibl=(vl-vh)*1000/(vdd-.05))
        ll,lh=logcross(lin,CRIT),logcross(sat,CRIT); m.update(vth_log=s*lh,dibl_log=(ll-lh)*1000/(vdd-.05))
        m["ss"]=cmp.subthreshold_slope(sat,CRIT)
    except Exception as e: m["note"]=repr(e)
    r=TGT[dev]; e={"ion":abs(m["ion"]/r["ion_a_per_um"]-1),"ioff":abs(math.log10(m["ioff"]/r["ioff_a_per_um"]))}
    if "vth" in m:
        e["vth"]=abs(m["vth"]/r["vth_v"]-1); e["minimax"]=max(e["vth"]/.15,e["ion"]/.3,e["ioff"]/2)
        e["cost"]=((abs(m["vth"])-abs(r["vth_v"]))/.03)**2+((m["ion"]-r["ion_a_per_um"])/5e-5)**2+(math.log10(m["ioff"]/r["ioff_a_per_um"])/.3)**2
        e["pass"]=e["minimax"]<=1
    return m,e
def run(name,dev,sdopt=None,**kw):
    """process + linear/saturation IdVg; cached by name."""
    wd=R/"runs"/name; f=wd/"result.json"
    if f.exists(): return json.loads(f.read_text())
    wd.mkdir(parents=True,exist_ok=True); k=dict(NM if dev=="nmos" else PM,**kw); t0=time.time()
    rec={"name":name,"device":dev,"knobs":k,"sdopt":sdopt}
    (wd/"sprocess.cmd").write_text(deck(dev,k))
    if sh("sprocess sprocess.cmd",wd): rec["error"]="sprocess"
    else:
        m=re.search(r"DOE: tox\s+([\d.]+)",(wd/"sprocess.log").read_text(errors="ignore")); rec["tox_nm"]=float(m[1])*1000 if m else None
        m=re.findall(r"(\d+)\s+(?:points|vertices|nodes)",(wd/"sprocess.log").read_text(errors="ignore")); rec["nodes"]=m[-1] if m else None
        for tag,vd in (("lin",.05),("sat",1.1)):
            (wd/f"{tag}.cmd").write_text(sdeck(dev,tag,vd,**(sdopt or {})))
            if sh(f"sdevice {tag}.cmd",wd): rec["error"]=f"sdevice {tag}"; break
        else:
            rec["metrics"],rec["errors"]=metrics(dev,curve(wd/"R_lin.plt"),curve(wd/"R_sat.plt"))
    rec["wall_s"]=round(time.time()-t0,1)
    if "error" not in rec: f.write_text(json.dumps(rec,indent=1))
    return rec
