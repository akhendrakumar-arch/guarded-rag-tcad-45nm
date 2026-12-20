#!/usr/bin/env python3
"""NMOS mesh-convergence study: coarse/medium/fine via scaling of all sprocess grid spacings.
Runs sprocess + sdevice (linear Id-Vg @0.05 V, sat Id-Vg @VDD, Id-Vd) per mesh in an isolated
work dir; the live generated/ and results/ trees are not touched. Metrics use the same
extractor functions as ai/compare_tcad_gpdk45.py. PMOS is not covered (its recipe is separate)."""
from __future__ import annotations
import json, math, re, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ai")); sys.path.insert(0, str(ROOT / "validators"))
import render_templates as rt
from compare_tcad_gpdk45 import curve, crossing, subthreshold_slope
OUT = ROOT / "reports" / "mesh_convergence"
MESHES = {"coarse": 2.0, "medium": 1.0, "fine": 0.5, "xfine": 0.25}
ONLY = sys.argv[1:]
SP = re.compile(r"(spacing=\s*)([0-9.eE+-]+)(\*\{\{GATE_LENGTH_UM\}\}|)")

def sh(cmd, cwd):
    t = time.time()
    r = subprocess.run(["tcsh", "-c", f"source /home/install/synopsys.cshrc >/dev/null; {cmd}"], cwd=cwd, capture_output=True, text=True, timeout=3600)
    return r.returncode, time.time() - t, (r.stdout + r.stderr)[-400:]

def scale_spacing(text, s):
    def f(m):
        return f"{m.group(1)}{float(m.group(2)) * s:.9g}{m.group(3)}"
    return SP.sub(f, text)

def run_mesh(name, s, request):
    wd = OUT / name; wd.mkdir(parents=True, exist_ok=True)
    mapping = rt.flatten_request(request); mapping["OUTPUT_TDR_BASE"] = "mesh_final"
    log = {"mesh": name, "spacing_scale": s}
    tpl = (ROOT / "templates" / "nmos_sprocess.cmd.tpl").read_text()
    (wd / "sprocess.cmd").write_text(rt.render(scale_spacing(tpl, s), mapping))
    rc, el, tail = sh("sprocess sprocess.cmd", wd); log["sprocess"] = {"rc": rc, "s": round(el, 1)}
    if rc or not (wd / "mesh_final_fps.tdr").exists(): log["error"] = tail; return log
    for key, tn in (("linear", "nmos_idvg_linear_des"), ("sat", "nmos_idvg_sat_des"), ("idvd", "nmos_idvd_des")):
        m = dict(mapping)
        txt = rt.render((ROOT / "templates" / f"{tn}.cmd.tpl").read_text(), m).replace("results/current_run/nmos_45nm_final_fps.tdr", "mesh_final_fps.tdr").replace("results/current_run/", "")
        (wd / f"{key}.cmd").write_text(txt)
        rc, el, tail = sh(f"sdevice {key}.cmd", wd); log[key] = {"rc": rc, "s": round(el, 1)}
        if rc: log["error"] = tail
    try:
        nodes = re.findall(r"(\d+)\s+(?:vertices|nodes)", (wd / "sprocess.log").read_text(errors="ignore"))
        log["nodes_reported"] = nodes[-1] if nodes else None
        lin, sat = curve(next(wd.glob("IdVg_*linear*.plt"))), curve(next(wd.glob("IdVg_*sat*.plt")))
        W = 1.0; crit = 1e-8 * W / (float(request["parameters"]["gate_length_nm"]) / 1000)
        vl, vh = crossing(lin, crit), crossing(sat, crit)
        vdd = float(request["parameters"]["vdd_v"])
        log["metrics"] = {"vth_sat_v": vh, "vth_lin_v": vl, "ion_a_per_um": sat[-1][1], "ioff_a_per_um": sat[0][1],
                          "ss_mv_dec": subthreshold_slope(sat, crit), "dibl_mv_v": (vl - vh) * 1000 / (vdd - 0.05)}
    except Exception as e: log["metric_error"] = repr(e)
    return log

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    request = json.loads((ROOT / "config/device_request.json").read_text())
    prev = {r["mesh"]: r for r in json.loads((OUT / "results.json").read_text())} if (OUT / "results.json").exists() else {}
    for n, sc in MESHES.items():
        if ONLY and n not in ONLY: continue
        for attempt in range(3):
            r = run_mesh(n, sc, request)
            if "error" not in r or "FlexNet" not in r["error"]: break
        prev[n] = r
    res = [prev[n] for n in MESHES if n in prev]
    (OUT / "results.json").write_text(json.dumps(res, indent=2))
    m = {r["mesh"]: r.get("metrics") for r in res}
    conv_all = {}
    for (an, bn) in (("coarse", "medium"), ("medium", "fine"), ("fine", "xfine")):
      if m.get(an) and m.get(bn):
        a, b = m[an], m[bn]
        conv = {"vth_rel_change_pct": abs(b["vth_sat_v"] - a["vth_sat_v"]) / abs(a["vth_sat_v"]) * 100,
                "ion_rel_change_pct": abs(b["ion_a_per_um"] - a["ion_a_per_um"]) / a["ion_a_per_um"] * 100,
                "ioff_decade_change": abs(math.log10(b["ioff_a_per_um"] / a["ioff_a_per_um"]))}
        conv["meets_suggested_criteria"] = conv["vth_rel_change_pct"] < 1 and conv["ion_rel_change_pct"] < 1 and conv["ioff_decade_change"] < 0.05
        conv_all[f"{an}->{bn}"] = conv
    (OUT / "convergence_summary.json").write_text(json.dumps(conv_all, indent=2)); print(json.dumps(conv_all, indent=2))
    print(json.dumps(res, indent=2))
main()
