#!/usr/bin/env python3
"""Overlay: TCAD Id-Vg vs fitted LEVEL-1 (Spectre) vs GPDK045 (Spectre), saturation bias, 27 C, 1.1 V, 0.5x designs."""
import json, re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ai")); sys.path.insert(0, str(ROOT / "validators"))
import compare_tcad_gpdk45 as cmp
OUT = ROOT / "reports/interface_overlay"
NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
def parse_nut(p):
    t = p.read_text(errors="replace"); t = t[t.find("Values:"):]; o = []
    for ln in t.splitlines()[1:]:
        n = NUM.findall(ln)
        if len(n) >= 3: o.append((float(n[-2]), abs(float(n[-1]))))
    return sorted((abs(a), b) for a, b in o)
def spectre(net, raw, cwd):
    for _ in range(4):
        r = subprocess.run(["tcsh", "-c", f"source /home/install/cshrc2 >/dev/null; spectre -64 +escchars +lqtimeout 120 -format nutascii -raw {raw} {net}"], cwd=cwd, capture_output=True, text=True)
        if "SPECTRE-209" not in r.stdout: break
    return r.returncode
data = {}
M = ROOT / "generated/v5_recal/models"
RF = ROOT / "reports/recalibration_fine_mesh"
for dev, s, tcadplt, refraw, mname in (
    ("nmos", 1, RF / "nmos/scan_3e+18_s0.5/IdVg_nmos_45nm_idvg_sat.plt", ROOT / "reports/pvt_sweep/ref/nmos/T+27_V1.1/sat.raw", "tcad_nmos_45nm"),
    ("pmos", -1, RF / "pmos/scan_1.15e+18_s0.5/IdVg_idvg_saturation.plt", ROOT / "generated/gpdk45_pmos_reference/saturation/dc_sweep.raw", "tcad_pmos_45nm")):
    wd = OUT / dev; wd.mkdir(parents=True, exist_ok=True)
    (wd / "l1.scs").write_text(f'''simulator lang=spectre
global 0
include "{M}/{mname}.scs"
parameters VGS=0
Vg (g 0) vsource dc=VGS
Vd (d 0) vsource dc={s*1.1}
X1 (d g 0 0) {mname}_cell w=1u l=0.045u
dc_sweep dc param=VGS start=0 stop={s*1.1} step=0.005
save Vd:p
tempOption options temp=27
''')
    spectre("l1.scs", "l1.raw", wd)
    tcad = sorted((abs(v), i) for v, i in cmp.curve(tcadplt))
    l1 = parse_nut(wd / "l1.raw"); ref = parse_nut(refraw)
    data[dev] = {"tcad": tcad, "level1": l1, "gpdk045": ref}
(OUT / "curves.json").write_text(json.dumps(data))
print({d: {k: len(v) for k, v in x.items()} for d, x in data.items()})
