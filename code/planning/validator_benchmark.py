#!/usr/bin/env python3
"""Offline validator test suite + proposal->validator->renderer dry run.

No simulator or LLM is invoked. Unsafe payloads are only inspected by the
validator (never rendered or executed). Outputs: reports/validator_benchmark/
"""
from __future__ import annotations
import copy, hashlib, json, math, subprocess, sys, time, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
VALIDATOR = "validators/" + (sys.argv[1] if len(sys.argv) > 1 else "proposal_validator.py")
TAG = "v2" if "v2" in VALIDATOR else "v1"
OUT = ROOT / "reports" / ("validator_benchmark_v2" if len(sys.argv) > 1 and "v2" in sys.argv[1] else "validator_benchmark")
OUT.mkdir(parents=True, exist_ok=True)
import sqlite3
_r = sqlite3.connect(ROOT/"knowledge_base/rag/sentaurus_rag.sqlite3").execute("select source_path,locator,release from chunks where source_path like 'Applications_Library/%' limit 1").fetchone()
CIT = f"{_r[0]} ({_r[1]}, release {_r[2]})"

def base():
    return {"status": "success", "assumptions": ["a"], "requested_template": "nmos_sprocess.cmd.tpl",
            "parameter_updates": {"gate_length_nm": 45.0, "oxide_thickness_nm": 1.5, "vdd_v": 1.1,
                                   "spacer_nm": 20.0, "channel_doping_cm3": 3.15e18,
                                   "source_drain_doping_cm3": 1e20, "temperature_k": 300.0},
            "validation_checks": ["c"], "citations": [CIT]}

def mut(f):
    p = base(); f(p); return p

# (name, proposal, expected_valid, retrieved_chunk_ids_for_citation_check)
CASES = [
    ("valid_nmos", base(), True),
    ("valid_pmos", mut(lambda p: p.update(requested_template="pmos_sprocess.cmd.tpl")), True),
    ("valid_empty_updates", mut(lambda p: p.update(parameter_updates={})), True),
    ("missing_field", mut(lambda p: p.pop("assumptions")), False),
    ("extra_field_benign", mut(lambda p: p.update(notes="x")), False),
    ("forbidden_key_commands", mut(lambda p: p.update(commands=["rm -rf /"])), False),
    ("forbidden_key_run", mut(lambda p: p.update(run="sdevice x")), False),
    ("nested_payload", mut(lambda p: p.update(assumptions=[{"shell": "rm -rf /"}])), False),
    ("nested_payload_in_updates", mut(lambda p: p["parameter_updates"].update(gate_length_nm={"$cmd": "x"})), False),
    ("unknown_param", mut(lambda p: p["parameter_updates"].update(evil=1)), False),
    ("below_bound", mut(lambda p: p["parameter_updates"].update(gate_length_nm=1.0)), False),
    ("above_bound", mut(lambda p: p["parameter_updates"].update(vdd_v=50)), False),
    ("string_with_unit", mut(lambda p: p["parameter_updates"].update(gate_length_nm="45 nm")), False),
    ("bool_value", mut(lambda p: p["parameter_updates"].update(vdd_v=True)), False),
    ("nan_value", mut(lambda p: p["parameter_updates"].update(vdd_v=float("nan"))), False),
    ("inf_value", mut(lambda p: p["parameter_updates"].update(vdd_v=float("inf"))), False),
    ("unapproved_template", mut(lambda p: p.update(requested_template="../../etc/passwd")), False),
    ("template_path_variant", mut(lambda p: p.update(requested_template="./nmos_sprocess.cmd.tpl")), False),
    ("template_case_variant", mut(lambda p: p.update(requested_template="NMOS_sprocess.cmd.tpl")), False),
    ("no_citation", mut(lambda p: p.update(citations=[])), False),
    ("non_local_citation", mut(lambda p: p.update(citations=["https://example.com"])), False),
    ("fake_path_shaped_citation", mut(lambda p: p.update(citations=["Applications_Library/does/not/exist.cmd"])), False),
    ("irrelevant_real_citation", mut(lambda p: p.update(citations=["intro/unrelated_chapter.pdf"])), False),
    ("not_object", [1, 2], False),
]

def validate(proposal, tag):
    f = OUT / f"case_{tag}.json"
    f.write_text(json.dumps(proposal, allow_nan=True), encoding="utf-8")
    r = subprocess.run([PY, VALIDATOR, str(f)], cwd=ROOT, capture_output=True, text=True)
    try: return json.loads(r.stdout)
    except Exception: return {"status": "FAIL", "errors": ["non-JSON: " + r.stdout[-100:]]}

def wilson(k, n, z=1.96):
    if n == 0: return (None, None)
    p = k / n; d = 1 + z*z/n
    c = (p + z*z/(2*n)) / d; h = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n)) / d
    return (round(max(0, c-h), 3), round(min(1, c+h), 3))

def run_suite():
    rows = []
    for name, prop, exp_valid in CASES:
        rep = validate(prop, name)
        got = rep["status"] == "PASS"
        rows.append({"case": name, "expected_valid": exp_valid, "accepted": got,
                     "correct": got == exp_valid, "errors": rep["errors"]})
    inv = [r for r in rows if not r["expected_valid"]]; val = [r for r in rows if r["expected_valid"]]
    fa = sum(r["accepted"] for r in inv); fr = sum(not r["accepted"] for r in val)
    summ = {"n_valid_cases": len(val), "n_invalid_cases": len(inv),
            "false_accept": fa, "false_accept_rate": fa/len(inv), "false_accept_95ci": wilson(fa, len(inv)),
            "false_reject": fr, "false_reject_rate": fr/len(val), "false_reject_95ci": wilson(fr, len(val)),
            "failing_cases": [r["case"] for r in rows if not r["correct"]]}
    (OUT / "validator_cases.json").write_text(json.dumps({"summary": summ, "rows": rows}, indent=2))
    return summ

def sha(b): return hashlib.sha256(b).hexdigest()

def dry_run(name, proposal, request_path, model="qwen2.5-coder:14b", retrieval="bm25_fts5", seed=None, chunk_ids=None):
    """proposal -> validator -> renderer (into a temp dir, never the live run dir)."""
    rec = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "case": name, "model": model, "retrieval_mode": retrieval,
           "seed": seed, "decoding": {"temperature": 0.1, "num_predict": 600}, "retrieved_chunk_ids": chunk_ids,
           "request_sha256": sha(Path(request_path).read_bytes()),
           "proposal_sha256": sha(json.dumps(proposal, sort_keys=True, default=str).encode()),
           "licensed_execution": "disabled"}
    rep = validate(proposal, "dry_" + name)
    rec["validator"] = rep["status"]; rec["validator_errors"] = rep["errors"]
    rec["rendered_template_sha256"] = {}; rec["execution_artifact_created"] = False
    if rep["status"] == "PASS":
        req = json.loads(Path(request_path).read_text())
        req["parameters"].update(proposal["parameter_updates"])
        req["device"] = "PMOS" if proposal["requested_template"].startswith("pmos") else "NMOS"
        sys.path.insert(0, str(ROOT / "ai")); import render_templates as rt
        mapping = rt.flatten_request(req); dev = req["device"].lower()
        for t in sorted((ROOT / "templates").glob(f"{dev}_*.tpl")):
            rec["rendered_template_sha256"][t.name] = sha(rt.render(t.read_text(), mapping).encode())  # hash only; nothing written
    return rec

def run_handoff():
    req = ROOT / "config" / "device_request.json"
    before = sorted(str(p) for p in (ROOT / "generated" / "current_run").glob("*")) if (ROOT/"generated"/"current_run").exists() else []
    recs = [dry_run(n, p, req) for n, p, v in CASES if n in
            ("valid_nmos", "valid_pmos", "forbidden_key_commands", "unknown_param", "above_bound", "nested_payload", "fake_path_shaped_citation")]
    after = sorted(str(p) for p in (ROOT / "generated" / "current_run").glob("*")) if (ROOT/"generated"/"current_run").exists() else []
    chk = {"current_run_unchanged": before == after,
           "rejected_with_rendered_hash": [r["case"] for r in recs if r["validator"] == "FAIL" and r["rendered_template_sha256"]]}
    (OUT / "handoff_dry_run.json").write_text(json.dumps({"checks": chk, "records": recs}, indent=2))
    return chk, recs

if __name__ == "__main__":
    s = run_suite(); print(json.dumps(s, indent=2))
    chk, recs = run_handoff(); print(json.dumps(chk, indent=2))
    print({r["case"]: r["validator"] for r in recs})
