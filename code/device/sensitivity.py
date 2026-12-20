#!/usr/bin/env python3
"""Local one-at-a-time sensitivity of the re-calibrated (0.5x-mesh) NMOS/PMOS designs.
Parameters: gate length (+-10%, noise check +-1%), channel/well doping (+-10%), gate-oxidation time (+-20%).
Metrics use a fixed constant-current criterion (1e-8*1um/45nm) for every variant so Vth is comparable.
Same mesh scale (0.5) for all runs; a +-1% Lg pair estimates the numerical noise floor."""
from __future__ import annotations
import json, math, re, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ai")); sys.path.insert(0, str(ROOT / "validators"))
import render_templates as rt
import compare_tcad_gpdk45 as cmp
OUT = ROOT / "reports" / "sensitivity"
SPN = re.compile(r"(spacing\s*=\s*)([0-9.eE+-]+)((?:\*\{\{GATE_LENGTH_UM\}\}|\*0\.045)?)")
PSRC = ROOT / "generated/pmos_calibration/channel/nwell_1.3e18_v8"
CRIT = 1e-8 / 0.045
BASE = {"nmos": {"lg": 45.0, "dop": 3.0e18, "ox": 0.05}, "pmos": {"lg": 45.0, "dop": 1.15e18, "ox": 0.05}}
CASES = [(None, None, 1.0)] + [(p, f"{p}{s}", 1 + s * a) for p, a in (("lg", .10), ("dop", .10), ("ox", .20)) for s in (-1, 1)] + [("lg", "lg_noise-", 0.99), ("lg", "lg_noise+", 1.01)]

def sh(cmd, cwd):
    for _ in range(4):
        r = subprocess.run(["tcsh", "-c", f"source /home/install/synopsys.cshrc >/dev/null; {cmd}"], cwd=cwd, capture_output=True, text=True, timeout=3600)
        if "FlexNet" not in r.stdout + r.stderr: break
    return r

def scale(t, s=0.5): return SPN.sub(lambda m: f"{m.group(1)}{float(m.group(2))*s:.9g}{m.group(3)}", t)

def run(dev, par, tag, f):
    v = dict(BASE[dev]); 
    if par: v[par] = v[par] * f
    wd = OUT / dev / tag; wd.mkdir(parents=True, exist_ok=True)
    if dev == "nmos":
        req = json.loads((ROOT / "config/device_request.json").read_text()); P = req["parameters"]
        P["gate_length_nm"], P["channel_doping_cm3"], P["gate_oxidation_time_min"] = v["lg"], v["dop"], v["ox"]
        mp = rt.flatten_request(req); mp["OUTPUT_TDR_BASE"] = "mesh_final"
        (wd / "sprocess.cmd").write_text(rt.render(scale((ROOT / "templates/nmos_sprocess.cmd.tpl").read_text()), mp))
        for k, tn in (("linear", "nmos_idvg_linear_des"), ("sat", "nmos_idvg_sat_des")):
            (wd / f"{k}.cmd").write_text(rt.render((ROOT / "templates" / f"{tn}.cmd.tpl").read_text(), mp).replace("results/current_run/nmos_45nm_final_fps.tdr", "mesh_final_fps.tdr").replace("results/current_run/", ""))
        cmds, lp, sp = ["linear", "sat"], "IdVg_nmos_45nm_idvg_linear.plt", "IdVg_nmos_45nm_idvg_sat.plt"
    else:
        t = (PSRC / "sprocess.cmd").read_text()
        t = t.replace("init concentration=1.3e18", f"init concentration={v['dop']:.6g}").replace("diffuse time=0.05<min>", f"diffuse time={v['ox']:.6g}<min>")
        t = t.replace("0.045", f"{v['lg']/1000:.9g}")
        (wd / "sprocess.cmd").write_text(scale(t))
        for k in ("idvg_saturation", "idvg_linear"): shutil.copy(PSRC / f"{k}.cmd", wd / f"{k}.cmd")
        cmds, lp, sp = ["idvg_saturation", "idvg_linear"], "IdVg_idvg_linear.plt", "IdVg_idvg_saturation.plt"
    if sh("sprocess sprocess.cmd", wd).returncode: return {"error": "sprocess"}
    for c in cmds:
        if sh(f"sdevice {c}.cmd", wd).returncode: return {"error": "sdevice " + c}
    try:
        cv = lambda p: sorted((abs(a), b) for a, b in cmp.curve(wd / p))
        lin, sat = cv(lp), cv(sp)
        vl, vh = cmp.crossing(lin, CRIT), cmp.crossing(sat, CRIT)
        tox = None
        m = re.findall(r"DOE: tox ([0-9.]+)", (wd / "sprocess.log").read_text(errors="ignore"))
        if m: tox = float(m[-1])
        return {"vth_v": vh, "ion_a_per_um": sat[-1][1], "ioff_a_per_um": sat[0][1], "ss_mv_dec": cmp.subthreshold_slope(sat, CRIT),
                "dibl_mv_v": (vl - vh) * 1000 / 1.05, "tox_um": tox, "values": v}
    except Exception as e: return {"error": repr(e)}

def main():
    OUT.mkdir(parents=True, exist_ok=True); res = {}
    for dev in ("nmos", "pmos"):
        res[dev] = {}
        for par, tag, f in CASES:
            res[dev][tag or "base"] = run(dev, par, tag or "base", f)
            (OUT / "results.json").write_text(json.dumps(res, indent=1)); print(dev, tag or "base", "ok" if "error" not in res[dev][tag or "base"] else res[dev][tag or "base"], flush=True)
    print("DONE")
main()
