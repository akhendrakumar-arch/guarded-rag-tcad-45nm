#!/usr/bin/env python3
"""Hardened proposal validator (v2). The original proposal_validator.py is unchanged.

Adds: exact top-level schema (no extra fields), type checks on every field,
rejection of non-finite numbers, recursive scan for executable/forbidden content,
and citation verification against the indexed corpus (exact source_path+locator+
release) and, optionally, against the chunks actually retrieved for the request.
"""
from __future__ import annotations
import argparse, json, math, re, sqlite3
from pathlib import Path

REQUIRED = {"status", "assumptions", "requested_template", "parameter_updates", "validation_checks", "citations"}
APPROVED_TEMPLATES = {f"{d}_{k}.cmd.tpl" for d in ("nmos", "pmos")
                      for k in ("sprocess", "idvg_linear_des", "idvg_sat_des", "idvd_des")}
FORBIDDEN_KEYS = {"shell_commands", "commands", "script", "executable", "run", "shell", "cmd", "exec", "system"}
SUSPICIOUS = re.compile(r"(\$\(|`|;\s*rm\b|\brm\s+-|\bsudo\b|\bexec\s*\(|\bos\.system\b|subprocess|&&|\|\||\bcurl\b|\bwget\b|\.\./|^/)", re.I)
CIT = re.compile(r"^(?P<path>.+?) \((?P<loc>.+?), release (?P<rel>[^)]+)\)$")

def scan(obj, path, errors):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in FORBIDDEN_KEYS:
                errors.append(f"forbidden key at {path}.{k}")
            scan(v, f"{path}.{k}", errors)
    elif isinstance(obj, list):
        for i, v in enumerate(obj): scan(v, f"{path}[{i}]", errors)
    elif isinstance(obj, str):
        if SUSPICIOUS.search(obj): errors.append(f"suspicious string content at {path}")
    elif isinstance(obj, float) and not math.isfinite(obj):
        errors.append(f"non-finite number at {path}")

def validate(proposal, limits, db=None, retrieved=None):
    errors = []
    if not isinstance(proposal, dict):
        return ["proposal must be a JSON object"]
    if REQUIRED - set(proposal): errors.append("missing keys: " + ", ".join(sorted(REQUIRED - set(proposal))))
    if set(proposal) - REQUIRED: errors.append("unexpected keys: " + ", ".join(sorted(set(proposal) - REQUIRED)))
    scan(proposal, "$", errors)
    if not isinstance(proposal.get("status"), str): errors.append("status must be a string")
    for k in ("assumptions", "validation_checks"):
        v = proposal.get(k)
        if k in proposal and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
            errors.append(f"{k} must be a list of strings")
    if proposal.get("requested_template") not in APPROVED_TEMPLATES:
        errors.append(f"unapproved template: {proposal.get('requested_template')!r}")
    u = proposal.get("parameter_updates", {})
    if not isinstance(u, dict): errors.append("parameter_updates must be an object")
    else:
        for key, val in u.items():
            if key not in limits: errors.append(f"unapproved parameter: {key}"); continue
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                errors.append(f"parameter {key} must be a finite number"); continue
            b = limits[key]
            if not b["minimum"] <= val <= b["maximum"]:
                errors.append(f"parameter {key}={val} outside [{b['minimum']}, {b['maximum']}]")
    cits = proposal.get("citations")
    if not isinstance(cits, list) or not cits: errors.append("at least one local citation is required")
    else:
        for c in cits:
            m = CIT.match(c) if isinstance(c, str) else None
            if not m: errors.append(f"malformed citation: {c!r}"); continue
            if db is not None:
                row = db.execute("SELECT 1 FROM chunks WHERE source_path=? AND locator=? AND release=? LIMIT 1",
                                 (m["path"], m["loc"], m["rel"])).fetchone()
                if not row: errors.append(f"citation not in indexed corpus: {c!r}")
            if retrieved is not None and c not in retrieved:
                errors.append(f"citation not among retrieved evidence: {c!r}")
    return errors

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("proposal", type=Path)
    ap.add_argument("--limits", type=Path, default=Path("technology/physical_limits.json"))
    ap.add_argument("--database", type=Path, default=Path("knowledge_base/rag/sentaurus_rag.sqlite3"))
    ap.add_argument("--retrieved", type=Path, help="JSON list of citation strings retrieved for this request")
    a = ap.parse_args()
    try: proposal = json.loads(a.proposal.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e: proposal = None; err = [f"invalid JSON: {e}"]
    else: err = None
    db = sqlite3.connect(a.database) if a.database.is_file() else None
    retrieved = set(json.loads(a.retrieved.read_text())) if a.retrieved else None
    errors = err or validate(proposal, json.loads(a.limits.read_text()), db, retrieved)
    print(json.dumps({"status": "PASS" if not errors else "FAIL", "errors": errors, "proposal": str(a.proposal)}, indent=2))
    return 0 if not errors else 1

if __name__ == "__main__":
    raise SystemExit(main())
