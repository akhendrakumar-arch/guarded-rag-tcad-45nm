#!/usr/bin/env python3
"""Full-curve TCAD vs GPDK045 validation for the re-calibrated (0.5x) designs, plus numerical checks.
Calibration bias set: Id-Vg at |Vd| = 0.05 and 1.1 V (the only biases used during calibration).
Held-out: Id-Vg at |Vd| = 0.3, 0.6, 0.9 V and all Id-Vd curves (|Vg| = 0.4..1.1 V). 27 C, TT, 1 um width.
Errors: linear NRMSE = rms(I_tcad - I_ref)/max(I_ref); log RMSE (decades) with a 1e-12 A/um floor (Id-Vg only).
Numerical checks: terminal-current conservation and a halved gate step."""
from __future__ import annotations
import json, math, os, re, shutil, subprocess, sys
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "validators")); sys.path.insert(0, str(ROOT / "ai"))
from current_validator import parse_delimited
import compare_tcad_gpdk45 as cmp
OUT = ROOT / "reports/full_curve"
DECKS = Path(os.environ.get("TCAD_DECK_DIR", Path(__file__).resolve().parent / "local_decks"))
RF = ROOT / "reports/recalibration_fine_mesh"
DEV = {"nmos": dict(s=1, d=RF / "nmos/scan_3e+18_s0.5", tdr="mesh_final_fps.tdr", deck="sat.cmd", model="g45n1svt"),
       "pmos": dict(s=-1, d=RF / "pmos/scan_1.15e+18_s0.5", tdr="n1p3v8_fps.tdr", deck="idvg_saturation.cmd", model="g45p1svt")}
VD = [0.05, 0.3, 0.6, 0.9, 1.1]; VG = [0.4, 0.6, 0.8, 1.0, 1.1]; FLOOR = 1e-12
NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")

def sh(cmd, cwd, setup):
    for _ in range(4):
        r = subprocess.run(["tcsh", "-c", f"source {setup} >/dev/null; {cmd}"], cwd=cwd, capture_output=True, text=True, timeout=1800)
        if "FlexNet" not in r.stdout + r.stderr and "SPECTRE-209" not in r.stdout + r.stderr: break
    return r

def make_deck(base, tag, s, mode, fixed, stop, step):
    head = base[:base.index("Solve {")]
    head = re.sub(r'Current="[^"]*"', f'Current="{tag}.plt"', head)
    head = re.sub(r'Plot="[^"]*"', f'Plot="{tag}_f.tdr"', head)
    head = re.sub(r'Output="[^"]*"', f'Output="{tag}.log"', head)
    fix, sw = ("drain", "gate") if mode == "idvg" else ("gate", "drain")
    t = (DECKS / "full_curve_solve.tpl").read_bytes().decode()  # not distributed, see README
    v = dict(FIXED=fix, SWEPT=sw, V_FIXED=f"{s*fixed:g}", V_STOP=f"{s*stop:g}", MAXSTEP=f"{step:g}")
    return head + re.sub(r"\[\[(\w+)\]\]", lambda m: v[m[1]], t)

def read_plt(p):
    cols, rows = parse_delimited(p); ix = {c: i for i, c in enumerate(cols)}
    a = np.array([[r[ix[k]] for k in ("gate OuterVoltage", "drain OuterVoltage", "drain TotalCurrent", "source TotalCurrent", "gate TotalCurrent", "substrate TotalCurrent")] for r in rows])
    return a  # Vg, Vd, Id, Is, Ig, Ib

def parse_nut(p):
    t = p.read_text(errors="replace"); t = t[t.find("Values:"):]; o = []
    for ln in t.splitlines()[1:]:
        n = NUM.findall(ln)
        if len(n) >= 3: o.append((float(n[-2]), abs(float(n[-1]))))
    o = sorted((abs(a), b) for a, b in o); return np.array(o)

def ref_curve(dev, mode, fixed, tag):
    d = DEV[dev]; s = d["s"]; wd = OUT / "ref" / dev; wd.mkdir(parents=True, exist_ok=True)
    if mode == "idvg":
        net = f'parameters VGS=0\nVg (g 0) vsource dc=VGS\nVd (d 0) vsource dc={s*fixed:g}\nsweep: dc param=VGS start=0 stop={s*1.1:g} step=0.005'
    else:
        net = f'parameters VDS=0\nVg (g 0) vsource dc={s*fixed:g}\nVd (d 0) vsource dc=VDS\nsweep: dc param=VDS start=0 stop={s*1.1:g} step=0.005'
    txt = f'simulator lang=spectre\nglobal 0\ninclude "/home/install/FOUNDRY/analog/45nm/models/spectre/gpdk045.scs" section=tt\n{net.splitlines()[0]}\n' + "\n".join(net.splitlines()[1:3]) + f'\nMref (d g 0 0) {d["model"]} w=1u l=45n\n{net.splitlines()[3].replace("sweep:", "dc_sweep")}\nsave Vd:p\ntempOption options temp=27\n'
    (wd / f"{tag}.scs").write_text(txt)
    sh(f"spectre -64 +escchars +lqtimeout 120 -format nutascii -raw {tag}.raw {tag}.scs", wd, "/home/install/cshrc2")
    return parse_nut(wd / f"{tag}.raw")

def errs(x, it, xr, ir, log):
    ir_i = np.interp(x, xr, ir)
    e = {"nrmse_lin": float(np.sqrt(np.mean((it - ir_i) ** 2)) / ir_i.max())}
    if log: e["rmse_log_dec"] = float(np.sqrt(np.mean((np.log10(np.maximum(it, FLOOR)) - np.log10(np.maximum(ir_i, FLOOR))) ** 2)))
    return e

def main():
    OUT.mkdir(parents=True, exist_ok=True); res = {}
    crit = 1e-8 / 0.045
    for dev, d in DEV.items():
        s = d["s"]; wd = OUT / dev; wd.mkdir(parents=True, exist_ok=True)
        shutil.copy(d["d"] / d["tdr"], wd / d["tdr"]); base = (d["d"] / d["deck"]).read_text()
        out = {"idvg": {}, "idvd": {}}; cons = []
        jobs = [("idvg", v, f"idvg_{v}", 0.025) for v in VD] + [("idvd", v, f"idvd_{v}", 0.025) for v in VG] + [("idvg", 1.1, "idvg_1.1_fine", 0.0125)]
        for mode, fixed, tag, step in jobs:
            (wd / f"{tag}.cmd").write_text(make_deck(base, tag, s, mode, fixed, 1.1, step))
            sh(f"sdevice {tag}.cmd", wd, "/home/install/synopsys.cshrc")
            try:
                a = read_plt(wd / f"R_{tag}.plt")
            except Exception as e:
                out[mode][tag] = {"error": repr(e)}; continue
            x = np.abs(a[:, 0] if mode == "idvg" else a[:, 1]); it = np.abs(a[:, 2]); o = np.argsort(x); x, it, a = x[o], it[o], a[o]
            resid = float(np.max(np.abs(a[:, 2] + a[:, 3] + a[:, 4] + a[:, 5])) / np.max(np.abs(a[:, 2])))
            rec = {"fixed_v": fixed, "n_points": int(len(x)), "current_residual_rel": resid, "x": x.tolist(), "i": it.tolist()}
            if tag.endswith("fine"):
                out["idvg"][tag] = rec
            else:
                ref = ref_curve(dev, mode, fixed, tag)
                rec["errors"] = errs(x, it, ref[:, 0], ref[:, 1], mode == "idvg"); rec["ref_x"] = ref[::4, 0].tolist(); rec["ref_i"] = ref[::4, 1].tolist()
                rec["heldout"] = not (mode == "idvg" and fixed in (0.05, 1.1))
                out[mode][tag] = rec
        # gm / gds at Vd=Vg=1.1
        try:
            g = out["idvg"]["idvg_1.1"]; xg, ig = np.array(g["x"]), np.array(g["i"]); xr, ir = np.array(g["ref_x"]), np.array(g["ref_i"])
            gm_t, gm_r = np.gradient(ig, xg), np.gradient(ir, xr)
            dd = out["idvd"]["idvd_1.1"]; xd, idd = np.array(dd["x"]), np.array(dd["i"]); xdr, idr = np.array(dd["ref_x"]), np.array(dd["ref_i"])
            gds_t, gds_r = (idd[-1] - idd[-3]) / (xd[-1] - xd[-3]), (idr[-1] - idr[-3]) / (xdr[-1] - xdr[-3])
            gon_t, gon_r = (idd[3] - idd[0]) / (xd[3] - xd[0]), (idr[3] - idr[0]) / (xdr[3] - xdr[0])
            out["small_signal"] = {"gm_max_tcad": float(gm_t.max()), "gm_max_ref": float(gm_r.max()), "gds_sat_tcad": float(gds_t), "gds_sat_ref": float(gds_r),
                                   "gon_tcad": float(gon_t), "gon_ref": float(gon_r)}
            # numerics: coarse(0.025) vs fine(0.0125) step, Vd=1.1
            f = out["idvg"]["idvg_1.1_fine"]; xf, iff = np.array(f["x"]), np.array(f["i"])
            def m(x, i): return {"vth": cmp.crossing(list(zip(x, i)), crit), "ion": float(i[-1]), "ioff": float(i[0])}
            c, fm = m(xg, ig), m(xf, iff)
            out["step_check"] = {"step_0.025": c, "step_0.0125": fm,
                                 "vth_change_mV": (fm["vth"] - c["vth"]) * 1000, "ion_rel_change_pct": abs(fm["ion"] - c["ion"]) / c["ion"] * 100,
                                 "ioff_decade_change": abs(math.log10(fm["ioff"] / c["ioff"]))}
            ref_sat = np.column_stack([xr, ir]); out["ref_ss_mv_dec"] = cmp.subthreshold_slope([tuple(r) for r in np.column_stack([g and np.array(ref_curve(dev, "idvg", 1.1, "ss_full")[:, 0]), ref_curve(dev, "idvg", 1.1, "ss_full")[:, 1]])], crit)
        except Exception as e: out["post_error"] = repr(e)
        out["max_current_residual_rel"] = max(v.get("current_residual_rel", 0) for fam in ("idvg", "idvd") for v in out[fam].values() if isinstance(v, dict))
        res[dev] = out
        (OUT / "results.json").write_text(json.dumps(res))
        print(dev, "done", flush=True)
    print("DONE")
main()
