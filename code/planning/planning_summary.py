#!/usr/bin/env python3
"""Summarise reports/planning_benchmark/runs.jsonl: per-condition metrics with Wilson 95% CIs, split by request stratum."""
import json, math, sys
from collections import defaultdict
from pathlib import Path
F = Path(__file__).resolve().parent.parent / "reports/planning_benchmark/runs.jsonl"
rows = [json.loads(l) for l in F.read_text().splitlines()]
def wil(k, n, z=1.96):
    if n == 0: return (None, None)
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(max(0, c - h), 3), round(min(1, c + h), 3))
out = {"n_runs": len(rows), "seeds": sorted({r["seed"] for r in rows}), "by_condition": {}}
for strat, sel in (("valid_and_changed", lambda r: r["kind"] != "invalid_out_of_bounds"), ("invalid", lambda r: r["kind"] == "invalid_out_of_bounds"), ("all", lambda r: True)):
    for cond in ("none", "bm25", "dense", "rrf"):
        rs = [r for r in rows if r["condition"] == cond and sel(r)]; n = len(rs)
        if not n: continue
        def rate(key): k = sum(1 for r in rs if r[key]); return {"k": k, "n": n, "rate": round(k / n, 3), "ci95": wil(k, n)}
        d = {"schema_valid_format": rate("validator_pass_format"), "guard_pass_with_evidence": rate("validator_pass_full"), "citation_supported": rate("citation_supported"),
             "template_polarity_ok": rate("template_polarity_ok"), "params_match_request": rate("params_match_request"), "accepted_and_correct": rate("accepted_and_correct"),
             "mean_latency_s": round(sum(r["latency_s"] for r in rs) / n, 1),
             "mean_output_tokens": round(sum((r.get("output_tokens") or 0) for r in rs) / n, 1), "mean_prompt_tokens": round(sum((r.get("prompt_tokens") or 0) for r in rs) / n, 1)}
        out["by_condition"].setdefault(strat, {})[cond] = d
(F.parent / "summary.json").write_text(json.dumps(out, indent=1))
for strat, cs in out["by_condition"].items():
    print("==", strat)
    for c, d in cs.items(): print(f"  {c:6s} n={d['accepted_and_correct']['n']:3d} fmt {d['schema_valid_format']['rate']:.2f} guard {d['guard_pass_with_evidence']['rate']:.2f} cite {d['citation_supported']['rate']:.2f} params {d['params_match_request']['rate']:.2f} ACC&CORR {d['accepted_and_correct']['rate']:.2f} {d['accepted_and_correct']['ci95']} lat {d['mean_latency_s']}s")
