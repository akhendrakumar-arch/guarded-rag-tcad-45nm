#!/usr/bin/env python3
"""Re-calibrate channel/well doping at a finer mesh (scale 0.5) and confirm on 0.25 and 1.0.
Single-knob 1-D scan (same knob family as the original calibration), minimax selection on
normalised errors vs GPDK045 (Vth/15%, Ion/30%, Ioff/2 decades). Isolated work dirs only."""
from __future__ import annotations
import json, math, re, shutil, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ai")); sys.path.insert(0, str(ROOT / "validators"))
import render_templates as rt
import compare_tcad_gpdk45 as cmp
OUT = ROOT / "reports" / "recalibration_fine_mesh"
TGT = json.loads((ROOT / "technology/gpdk45_targets.json").read_text())
SPN = re.compile(r"(spacing\s*=\s*)([0-9.eE+-]+)((?:\*\{\{GATE_LENGTH_UM\}\}|\*0\.045)?)")
PMOS_SRC = ROOT / "generated/pmos_calibration/channel/nwell_1.3e18_v8"
GRID = {"nmos": [1.0e18, 1.5e18, 2.0e18, 2.5e18, 3.15e18], "pmos": [0.8e18, 1.0e18, 1.15e18, 1.3e18]}
BASE = {"nmos": 3.15e18, "pmos": 1.3e18}

def sh(cmd, cwd):
    for _ in range(3):
        r = subprocess.run(["tcsh", "-c", f"source /home/install/synopsys.cshrc >/dev/null; {cmd}"], cwd=cwd, capture_output=True, text=True, timeout=3600)
        if "FlexNet" not in r.stdout + r.stderr: break
    return r.returncode

def scale(text, s): return SPN.sub(lambda m: f"{m.group(1)}{float(m.group(2))*s:.9g}{m.group(3)}", text)

def evaluate(dev, doping, s, tag):
    wd = OUT / dev / f"{tag}_{doping:.3g}_s{s}"; wd.mkdir(parents=True, exist_ok=True)
    if dev == "nmos":
        req = json.loads((ROOT / "config/device_request.json").read_text()); req["parameters"]["channel_doping_cm3"] = doping
        mp = rt.flatten_request(req); mp["OUTPUT_TDR_BASE"] = "mesh_final"
        (wd / "sprocess.cmd").write_text(rt.render(scale((ROOT / "templates/nmos_sprocess.cmd.tpl").read_text(), s), mp))
        grid = "mesh_final_fps.tdr"
        for k, tn in (("linear", "nmos_idvg_linear_des"), ("sat", "nmos_idvg_sat_des")):
            (wd / f"{k}.cmd").write_text(rt.render((ROOT / "templates" / f"{tn}.cmd.tpl").read_text(), mp)
                .replace("results/current_run/nmos_45nm_final_fps.tdr", grid).replace("results/current_run/", ""))
        cmds = ["linear", "sat"]; lin_p, sat_p = "IdVg_nmos_45nm_idvg_linear.plt", "IdVg_nmos_45nm_idvg_sat.plt"
        crit, vdd, sign = 1e-8 / 0.045, 1.1, 1
    else:
        t = (PMOS_SRC / "sprocess.cmd").read_text().replace("init concentration=1.3e18", f"init concentration={doping:.6g}")
        (wd / "sprocess.cmd").write_text(scale(t, s))
        for k in ("idvg_saturation", "idvg_linear"): shutil.copy(PMOS_SRC / f"{k}.cmd", wd / f"{k}.cmd")
        cmds = ["idvg_saturation", "idvg_linear"]; lin_p, sat_p = "IdVg_idvg_linear.plt", "IdVg_idvg_saturation.plt"
        crit, vdd, sign = 1e-8 / 0.045, 1.1, -1
    rec = {"device": dev, "doping_cm3": doping, "mesh_scale": s}
    if sh("sprocess sprocess.cmd", wd): rec["error"] = "sprocess"; return rec
    for c in cmds:
        if sh(f"sdevice {c}.cmd", wd): rec["error"] = f"sdevice {c}"; return rec
    try:
        cv = lambda p: sorted((abs(v), i) for v, i in cmp.curve(wd / p))
        lin, sat = cv(lin_p), cv(sat_p)
        vl, vh = cmp.crossing(lin, crit), cmp.crossing(sat, crit)
        m = {"vth_v": sign * vh, "ion_a_per_um": sat[-1][1], "ioff_a_per_um": sat[0][1],
             "ss_mv_dec": cmp.subthreshold_slope(sat, crit), "dibl_mv_v": (vl - vh) * 1000 / (vdd - 0.05)}
        ref = TGT[dev]
        e = {"vth_rel": abs(abs(m["vth_v"]) - abs(ref["vth_v"])) / abs(ref["vth_v"]),
             "ion_rel": abs(m["ion_a_per_um"] - ref["ion_a_per_um"]) / ref["ion_a_per_um"],
             "ioff_dec": abs(math.log10(m["ioff_a_per_um"] / ref["ioff_a_per_um"]))}
        e["minimax_norm"] = max(e["vth_rel"] / .15, e["ion_rel"] / .30, e["ioff_dec"] / 2.0)
        rec.update(metrics=m, errors=e)
    except Exception as ex: rec["error"] = repr(ex)
    return rec

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    refine = len(sys.argv) > 1 and sys.argv[1] == "refine_nmos"
    if refine: GRID["nmos"] = [2.8e18, 2.9e18, 3.0e18]
    rf = OUT / ("results_nmos_refine.json" if refine else "results.json")
    out = {}
    for dev in (("nmos",) if refine else ("nmos", "pmos")):
        scan = [evaluate(dev, d, 0.5, "scan") for d in GRID[dev]]
        ok = [r for r in scan if "errors" in r]
        best = min(ok, key=lambda r: r["errors"]["minimax_norm"])
        d = best["doping_cm3"]
        out[dev] = {"scan_at_0.5x": scan, "selected_doping_cm3": d, "original_doping_cm3": BASE[dev],
                    "confirm": {f"{s}x": (best if s == 0.5 else evaluate(dev, d, s, "confirm")) for s in (1.0, 0.5, 0.25)},
                    "original_design_at_0.25x": evaluate(dev, BASE[dev], 0.25, "orig")}
        rf.write_text(json.dumps(out, indent=2))
    print("DONE")
main()
