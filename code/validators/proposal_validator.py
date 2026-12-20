#!/usr/bin/env python3
"""Validate that a Qwen TCAD proposal is structured, bounded, and non-executable."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


REQUIRED = {"status", "assumptions", "requested_template", "parameter_updates", "validation_checks", "citations"}
APPROVED_TEMPLATES = {
    "nmos_sprocess.cmd.tpl", "pmos_sprocess.cmd.tpl",
    "nmos_idvg_linear_des.cmd.tpl", "nmos_idvg_sat_des.cmd.tpl", "nmos_idvd_des.cmd.tpl",
    "pmos_idvg_linear_des.cmd.tpl", "pmos_idvg_sat_des.cmd.tpl", "pmos_idvd_des.cmd.tpl",
}
FORBIDDEN_KEYS = {"shell_commands", "commands", "script", "executable", "run"}
CITATION = re.compile(r"(?:manuals/PDFManual/data/|Applications_Library/|(?:intro|swb|sp|sd|sde|smesh|sv|tcl|python|tcadtospice|tips)/).+")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proposal", type=Path)
    parser.add_argument("--limits", type=Path, default=Path("technology/physical_limits.json"))
    args = parser.parse_args()
    proposal = json.loads(args.proposal.read_text(encoding="utf-8"))
    limits = json.loads(args.limits.read_text(encoding="utf-8"))
    errors: list[str] = []
    if not isinstance(proposal, dict):
        errors.append("proposal must be a JSON object")
        proposal = {}
    missing = sorted(REQUIRED - set(proposal))
    if missing:
        errors.append("missing keys: " + ", ".join(missing))
    forbidden = sorted(FORBIDDEN_KEYS & set(proposal))
    if forbidden:
        errors.append("forbidden executable keys: " + ", ".join(forbidden))
    template = proposal.get("requested_template")
    if template not in APPROVED_TEMPLATES:
        errors.append(f"unapproved template: {template!r}")
    updates = proposal.get("parameter_updates", {})
    if not isinstance(updates, dict):
        errors.append("parameter_updates must be an object")
    else:
        for key, value in updates.items():
            if key not in limits:
                errors.append(f"unapproved parameter: {key}")
                continue
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                errors.append(f"parameter {key} must be numeric")
                continue
            bounds = limits[key]
            if not bounds["minimum"] <= value <= bounds["maximum"]:
                errors.append(f"parameter {key}={value} outside [{bounds['minimum']}, {bounds['maximum']}]")
    citations = proposal.get("citations", [])
    if not isinstance(citations, list) or not citations:
        errors.append("at least one local citation is required")
    elif any(not isinstance(item, str) or not CITATION.search(item) for item in citations):
        errors.append("every citation must identify an indexed local source")
    report = {"status": "PASS" if not errors else "FAIL", "errors": errors, "proposal": str(args.proposal)}
    print(json.dumps(report, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
