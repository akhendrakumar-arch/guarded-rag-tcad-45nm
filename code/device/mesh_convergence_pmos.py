#!/usr/bin/env python3
"""PMOS mesh-convergence study using the archived final recipe (channel/nwell_1.3e18_v8).
Same joint process+device grid scaling and metric extractor as ai/mesh_convergence.py."""
from __future__ import annotations
import json, math, re, shutil, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "validators"))
import importlib.util
spec = importlib.util.spec_from_file_location("cmp", ROOT / "ai/compare_tcad_gpdk45.py"); cmp = importlib.util.module_from_spec(spec); sys.path.insert(0, str(ROOT/"ai")); spec.loader.exec_module(cmp)
SRC = ROOT / "generated/pmos_calibration/channel/nwell_1.3e18_v8"
OUT = ROOT / "reports" / "mesh_convergence_pmos"
MESHES = {"coarse": 2.0, "medium": 1.0, "fine": 0.5, "xfine": 0.25}
SP = re.compile(r"(spacing=)([0-9.eE+-]+)(\*0\.045|)")

def sh(cmd, cwd):
    t = time.time()
    r = subprocess.run(["tcsh", "-c", f"source /home/install/synopsys.cshrc >/dev/null; {cmd}"], cwd=cwd, capture_output=True, text=True, timeout=3600)
    return r.returncode, time.time() - t, (r.stdout + r.stderr)[-300:]

def one(name, s):
    wd = OUT / name; shutil.rmtree(wd, ignore_errors=True); wd.mkdir(parents=True)
    (wd / "sprocess.cmd").write_text(SP.sub(lambda m: f"{m.group(1)}{float(m.group(2))*s:.9g}{m.group(3)}", (SRC / "sprocess.cmd").read_text()))
    log = {"mesh": name, "spacing_scale": s}
    rc, el, tail = sh("sprocess sprocess.cmd", wd); log["sprocess_s"] = round(el, 1)
    if rc: log["error"] = tail; return log
    for k in ("idvg_saturation", "idvg_linear"):
        shutil.copy(SRC / f"{k}.cmd", wd / f"{k}.cmd")
        rc, el, tail = sh(f"sdevice {k}.cmd", wd)
        if rc: log["error"] = tail
    try:
        lin, sat = cmp.curve(wd / "IdVg_idvg_linear.plt"), cmp.curve(wd / "IdVg_idvg_saturation.plt")
        crit = 1e-8 / 0.045
        vl, vh = cmp.crossing(lin, crit), cmp.crossing(sat, crit)
        log["metrics"] = {"vth_sat_v": vh, "vth_lin_v": vl, "ion_a_per_um": sat[-1][1], "ioff_a_per_um": sat[0][1],
                          "ss_mv_dec": cmp.subthreshold_slope(sat, crit), "dibl_mv_v": (vl - vh) * 1000 / 1.05}
    except Exception as e: log["metric_error"] = repr(e)
    return log

OUT.mkdir(parents=True, exist_ok=True)
res = {}
for n, s in MESHES.items():
    for _ in range(3):
        r = one(n, s)
        if "FlexNet" not in r.get("error", ""): break
    res[n] = r
(OUT / "results.json").write_text(json.dumps(list(res.values()), indent=2))
conv = {}
names = list(MESHES)
for a, b in zip(names, names[1:]):
    A, B = res[a].get("metrics"), res[b].get("metrics")
    if A and B:
        c = {"vth_rel_change_pct": abs(B["vth_sat_v"]-A["vth_sat_v"])/abs(A["vth_sat_v"])*100,
             "ion_rel_change_pct": abs(B["ion_a_per_um"]-A["ion_a_per_um"])/A["ion_a_per_um"]*100,
             "ioff_decade_change": abs(math.log10(B["ioff_a_per_um"]/A["ioff_a_per_um"]))}
        c["meets_suggested_criteria"] = c["vth_rel_change_pct"] < 1 and c["ion_rel_change_pct"] < 1 and c["ioff_decade_change"] < 0.05
        conv[f"{a}->{b}"] = c
(OUT / "convergence_summary.json").write_text(json.dumps(conv, indent=2))
print(json.dumps({"conv": conv, "metrics": {k: v.get("metrics") or v for k, v in res.items()}}, indent=1))
