#!/usr/bin/env python3
"""Extract Sentaurus NMOS metrics and compare them with local GPDK045 targets."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "validators"))
from current_validator import DRAIN_NAMES, parse_delimited, pick  # noqa: E402


def curve(path: Path) -> list[tuple[float, float]]:
    columns, rows = parse_delimited(path)
    vi = pick(columns, ("gate OuterVoltage",))
    ii = pick(columns, DRAIN_NAMES)
    if vi is None or ii is None:
        raise ValueError(f"gate voltage or drain current missing in {path}")
    result = sorted((row[vi], abs(row[ii])) for row in rows if len(row) > max(vi, ii))
    if len(result) < 5:
        raise ValueError(f"too few points in {path}")
    return result


def crossing(points: list[tuple[float, float]], target: float) -> float:
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if y0 <= target <= y1 and y1 != y0:
            return x0 + (x1 - x0) * (target - y0) / (y1 - y0)
    raise ValueError(f"current criterion {target:g} not crossed")


def subthreshold_slope(points: list[tuple[float, float]], criterion: float) -> float:
    selected = [(v, math.log10(i)) for v, i in points if criterion / 10 <= i <= criterion and i > 0]
    if len(selected) < 3:
        selected = [(v, math.log10(i)) for v, i in points if criterion / 100 <= i <= criterion and i > 0]
    if len(selected) < 3:
        raise ValueError("insufficient subthreshold points for SS")
    xm = sum(x for x, _ in selected) / len(selected)
    ym = sum(y for _, y in selected) / len(selected)
    slope = sum((x - xm) * (y - ym) for x, y in selected) / sum((x - xm) ** 2 for x, _ in selected)
    return 1000.0 / slope


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--linear", type=Path, default=Path("results/current_run/IdVg_nmos_45nm_idvg_linear.plt"))
    parser.add_argument("--saturation", type=Path, default=Path("results/current_run/IdVg_nmos_45nm_idvg_sat.plt"))
    parser.add_argument("--targets", type=Path, default=Path("technology/gpdk45_targets.json"))
    parser.add_argument("--output", type=Path, default=Path("reports/tcad_gpdk45_comparison.json"))
    args = parser.parse_args()
    resolve = lambda p: p if p.is_absolute() else ROOT / p
    targets = json.loads(resolve(args.targets).read_text(encoding="utf-8"))
    nominal, reference, tolerance = targets["nominal"], targets["nmos"], targets["tolerances"]
    linear, saturation = curve(resolve(args.linear)), curve(resolve(args.saturation))
    width_um = float(nominal["reference_width_um"])
    length_um = float(nominal["gate_length_nm"]) / 1000.0
    criterion = 1e-8 * width_um / length_um
    vth_low = crossing(linear, criterion)
    vth_high = crossing(saturation, criterion)
    measured = {
        "vth_v": vth_high,
        "vth_linear_v": vth_low,
        "ion_a_per_um": saturation[-1][1] / width_um,
        "ioff_a_per_um": saturation[0][1] / width_um,
        "subthreshold_slope_mv_dec": subthreshold_slope(saturation, criterion),
        "dibl_mv_v": (vth_low - vth_high) * 1000.0 / (float(nominal["vdd_v"]) - 0.05),
        "points_per_curve": {"linear": len(linear), "saturation": len(saturation)},
        "current_dimension_assumption": "Sentaurus 2D terminal current interpreted as A/um",
    }
    comparisons: dict[str, dict[str, float | bool | str]] = {}
    for name in ("vth_v", "ion_a_per_um"):
        rel = abs(measured[name] - reference[name]) / abs(reference[name])
        limit = tolerance["vth_relative" if name == "vth_v" else "ion_relative"]
        comparisons[name] = {"reference": reference[name], "measured": measured[name],
                             "relative_error": rel, "limit": limit, "pass": rel <= limit}
    decades = abs(math.log10(measured["ioff_a_per_um"] / reference["ioff_a_per_um"]))
    comparisons["ioff_a_per_um"] = {"reference": reference["ioff_a_per_um"],
        "measured": measured["ioff_a_per_um"], "decade_error": decades,
        "limit": tolerance["ioff_decades"], "pass": decades <= tolerance["ioff_decades"]}
    # SS and DIBL have targets but no acceptance tolerances in the current schema.
    for name in ("subthreshold_slope_mv_dec", "dibl_mv_v"):
        comparisons[name] = {"reference": reference[name], "measured": measured[name],
                             "status": "REPORTED_NO_CONFIGURED_TOLERANCE"}
    required = ("vth_v", "ion_a_per_um", "ioff_a_per_um")
    status = "PASS" if all(bool(comparisons[name]["pass"]) for name in required) else "CALIBRATION_REQUIRED"
    report = {"status": status, "conditions": nominal, "measured": measured,
              "comparisons": comparisons, "required_metrics": list(required)}
    output = resolve(args.output); output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
