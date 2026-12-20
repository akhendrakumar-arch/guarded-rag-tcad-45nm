#!/usr/bin/env python3
"""Frozen-parameter temperature/supply sweep of the re-calibrated (0.5x-mesh) designs vs GPDK045 (TT).
T in {-40,27,125} C, |VDD| in {0.9,1.0,1.1} V, drain biases 0.05 V and VDD: 2 devices x 3 x 3 x 2 = 36 TCAD
transfer sweeps + 36 Spectre reference sweeps. No refitting. Process corners are NOT varied (no foundry
corner mapping for the TCAD structures). Isolated work dirs under reports/pvt_sweep."""
from __future__ import annotations
import json, math, re, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ai")); sys.path.insert(0, str(ROOT / "validators"))
import compare_tcad_gpdk45 as cmp
OUT = ROOT / "reports" / "pvt_sweep"
RF = ROOT / "reports/recalibration_fine_mesh"
DEV = {
 "nmos": {"dir": RF / "nmos/scan_3e+18_s0.5", "tdr": "mesh_final_fps.tdr", "sign": 1,
          "cmds": {"linear": "linear.cmd", "sat": "sat.cmd"}, "plt": {"linear": "IdVg_nmos_45nm_idvg_linear.plt", "sat": "IdVg_nmos_45nm_idvg_sat.plt"},
          "tpl": "gpdk45_nmos_reference.scs.tpl"},
 "pmos": {"dir": RF / "pmos/scan_1.15e+18_s0.5", "tdr": "n1p3v8_fps.tdr", "sign": -1,
          "cmds": {"linear": "idvg_linear.cmd", "sat": "idvg_saturation.cmd"}, "plt": {"linear": "IdVg_idvg_linear.plt", "sat": "IdVg_idvg_saturation.plt"},
          "tpl": "gpdk45_pmos_reference.scs.tpl"},
}
TEMPS_C = [-40.0, 27.0, 125.0]; VDDS = [0.9, 1.0, 1.1]
CRIT = 1e-8 / 0.045  # A/um, W=1um L=45nm (same constant-current criterion as the paper)

def ss(c):
    try: return cmp.subthreshold_slope(c, CRIT)
    except Exception: return None

def sh(cmd, cwd, shell_setup):
    for _ in range(4):
        r = subprocess.run(["tcsh", "-c", f"source {shell_setup} >/dev/null; {cmd}"], cwd=cwd, capture_output=True, text=True, timeout=1800)
        if "FlexNet" not in r.stdout + r.stderr and "SPECTRE-209" not in r.stdout + r.stderr: break
    return r

def tcad_run(dev, tc, vdd):
    d = DEV[dev]; s = d["sign"]; wd = OUT / dev / f"T{tc:+.0f}_V{vdd}"; wd.mkdir(parents=True, exist_ok=True)
    shutil.copy(d["dir"] / d["tdr"], wd / d["tdr"])
    for k, c in d["cmds"].items():
        t = (d["dir"] / c).read_text()
        t = t.replace('Physics { EffectiveIntrinsicDensity(OldSlotboom) }', f'Physics {{ EffectiveIntrinsicDensity(OldSlotboom) Temperature={tc + 273.15} }}', 1)
        # goals: drain linear 0.05 stays; drain sat and gate sweep -> VDD
        def goal(m):
            name, v = m.group(1), float(m.group(2))
            if name == "gate" or abs(abs(v) - 1.1) < 1e-9: v = s * vdd
            return f'Goal {{ Name="{name}" Voltage={v:g} }}'
        t = re.sub(r'Goal \{ Name="(\w+)" Voltage=([-0-9.eE+]+) \}', goal, t)
        # grid path (NMOS decks reference mesh_final_fps.tdr; PMOS reference local n1p3v8_fps.tdr)
        (wd / c).write_text(t)
        sh(f"sdevice {c}", wd, "/home/install/synopsys.cshrc")
    cv = lambda p: sorted((abs(v), i) for v, i in cmp.curve(wd / p))
    lin, sat = cv(d["plt"]["linear"]), cv(d["plt"]["sat"])
    vl, vh = cmp.crossing(lin, CRIT), cmp.crossing(sat, CRIT)
    return {"vth_v": vh, "vth_lin_v": vl, "ion_a_per_um": sat[-1][1], "ioff_a_per_um": sat[0][1],
            "ss_mv_dec": ss(sat), "dibl_mv_v": (vl - vh) * 1000 / (vdd - 0.05)}

NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
def parse_nut(p):
    txt = p.read_text(errors="replace"); txt = txt[txt.find("Values:"):]; out = []
    for ln in txt.splitlines()[1:]:
        n = NUM.findall(ln)
        if len(n) >= 3: out.append((float(n[-2]), abs(float(n[-1]))))
    return sorted((abs(v), i) for v, i in out)

def ref_run(dev, tc, vdd):
    d = DEV[dev]; s = d["sign"]; wd = OUT / "ref" / dev / f"T{tc:+.0f}_V{vdd}"; wd.mkdir(parents=True, exist_ok=True)
    tpl = (ROOT / "templates" / d["tpl"]).read_text(); res = {}
    for label, vds in (("linear", 0.05), ("sat", vdd)):
        txt = tpl
        for k, v in {"VDS_V": s * vds, "VGS_STOP_V": s * vdd, "VDD_V": vdd, "WIDTH_UM": 1.0, "LENGTH_NM": 45.0, "GATE_STEP_V": 0.005, "TEMPERATURE_C": tc}.items():
            txt = txt.replace("{{" + k + "}}", str(v))
        (wd / f"{label}.scs").write_text(txt)
        sh(f"spectre -64 +escchars +lqtimeout 120 -format nutascii -raw {label}.raw {label}.scs", wd, "/home/install/cshrc2")
        res[label] = parse_nut(wd / f"{label}.raw")
    vl, vh = cmp.crossing(res["linear"], CRIT), cmp.crossing(res["sat"], CRIT)
    return {"vth_v": vh, "vth_lin_v": vl, "ion_a_per_um": res["sat"][-1][1], "ioff_a_per_um": res["sat"][0][1],
            "ss_mv_dec": ss(res["sat"]), "dibl_mv_v": (vl - vh) * 1000 / (vdd - 0.05)}

def main():
    OUT.mkdir(parents=True, exist_ok=True); rows = []
    for dev in DEV:
        for tc in TEMPS_C:
            for vdd in VDDS:
                row = {"device": dev, "temp_c": tc, "vdd_v": vdd}
                for k, fn in (("tcad", tcad_run), ("ref", ref_run)):
                    try: row[k] = fn(dev, tc, vdd)
                    except Exception as e: row[k] = {"error": repr(e)}
                if "error" not in row["tcad"] and "error" not in row["ref"]:
                    t, r = row["tcad"], row["ref"]
                    row["errors"] = {"vth_rel": abs(t["vth_v"] - r["vth_v"]) / abs(r["vth_v"]),
                                     "ion_rel": abs(t["ion_a_per_um"] - r["ion_a_per_um"]) / r["ion_a_per_um"],
                                     "ioff_dec": abs(math.log10(t["ioff_a_per_um"] / r["ioff_a_per_um"]))}
                rows.append(row); (OUT / "results.json").write_text(json.dumps(rows, indent=1)); print(dev, tc, vdd, row.get("errors", row), flush=True)
    print("DONE")
main()
