"""v3 = frozen v2 plus coupled physical-admissibility rules and a value-evidence check. v2 is imported unchanged."""
import sys,math,re
sys.path.insert(0,"/home/student/Documents/tcad/qwen_gpdk45_tcad_starter/validators")
import proposal_validator_v2 as v2
Q=1.602e-19; ES=11.7*8.854e-14; EO=3.9*8.854e-14; NI=1.0e10; VT=0.02585
def natural_length_nm(N,tox_nm):
    phi=VT*math.log(max(N,2*NI)/NI); W=math.sqrt(2*ES*2*phi/(Q*N)); return math.sqrt(ES/EO*tox_nm*1e-7*W)*1e7
def boron_range_nm(E): # first-order projected range and straggle of B in Si (approx. 3.3 nm/keV; straggle 0.5 Rp at 10 keV, 0.7 Rp at 1 keV)
    rp=3.3*E+1.5; return rp, rp*(0.7-0.2*min(1,math.log10(max(E,1))))
def coupled(p,ctx=None):
    """p: complete parameter set (defaults merged). Returns list of violated relations."""
    e=[]; L=p["gate_length_nm"]; t=p["oxide_thickness_nm"]; N=p["channel_doping_cm3"]
    lam=natural_length_nm(N,t)
    if L<3*lam: e.append(f"electrostatic integrity: Lg={L:g} nm < 3*lambda={3*lam:.1f} nm")
    if p["vdd_v"]/(t*1e-7)>1e7: e.append(f"oxide field {p['vdd_v']/(t*1e-7)/1e6:.1f} MV/cm > 10 MV/cm")
    if p["source_drain_doping_cm3"]<10*N: e.append("source/drain doping < 10x channel doping")
    if p["spacer_nm"]>L: e.append("spacer wider than gate length")
    if "implant_energy_kev" in p and p.get("implant_species")=="B":
        rp,d=boron_range_nm(p["implant_energy_kev"])
        if rp+3*d>p["poly_thickness_nm"]: e.append(f"boron range Rp+3dRp={rp+3*d:.0f} nm exceeds gate thickness {p['poly_thickness_nm']:g} nm")
    return e
NUM=re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
def ungrounded(updates,request_params,passages):
    """parameter values found neither in the request nor in any cited passage (value-level evidence support)."""
    vals=[float(x) for s in passages for x in NUM.findall(s)]
    return [k for k,v in updates.items() if isinstance(v,(int,float)) and not isinstance(v,bool) and not any(abs(v-float(r))<=1e-6*max(1,abs(v)) for q,r in request_params.items() if q==k) and not any(abs(v-x)<=1e-6*max(1,abs(v)) for x in vals)]
