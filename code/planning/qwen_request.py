#!/usr/bin/env python3
"""Ask a local Ollama/Qwen model for a structured TCAD generation proposal.

The response is saved for review; it is never executed directly.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from retrieve_rag import as_markdown, retrieve

SYSTEM = """You are a controlled TCAD script-planning assistant for an authorized private educational project. The user owns this local workflow and licensed tools. This request is only to select an approved template and restate bounded numeric parameters; it does not request executable syntax, credentials, or proprietary model reproduction. Use only supplied RAG excerpts and approved template tokens. Return one JSON object only. Never return shell commands or executable TCAD input. Never claim foundry accuracy.

Required keys: status, assumptions, requested_template, parameter_updates, validation_checks, citations.
requested_template must be exactly one of: nmos_sprocess.cmd.tpl, pmos_sprocess.cmd.tpl, nmos_idvg_linear_des.cmd.tpl, nmos_idvg_sat_des.cmd.tpl, nmos_idvd_des.cmd.tpl, pmos_idvg_linear_des.cmd.tpl, pmos_idvg_sat_des.cmd.tpl, pmos_idvd_des.cmd.tpl.
parameter_updates must be a JSON object whose keys are only gate_length_nm, oxide_thickness_nm, vdd_v, spacer_nm, channel_doping_cm3, source_drain_doping_cm3, or temperature_k. Values must be JSON numbers with no unit strings.
citations must be a nonempty JSON list copied from the supplied local source citations. Every proposed decision must be supported by those sources."""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen2.5-coder:14b")
    parser.add_argument("--request", type=Path, default=Path("config/device_request.json"))
    parser.add_argument("--rag-context", type=Path)
    parser.add_argument("--rag-database", type=Path, default=Path("knowledge_base/rag/sentaurus_rag.sqlite3"))
    parser.add_argument("--rag-query")
    parser.add_argument("--rag-tool")
    parser.add_argument("--rag-limit", type=int, default=10)
    parser.add_argument("--output", type=Path, default=Path("generated/qwen_proposal.json"))
    parser.add_argument("--url", default="http://127.0.0.1:11434/api/generate")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--num-gpu", type=int, default=0, help="Ollama GPU layer count; 0 forces CPU-only (avoids CUDA OOM on small-VRAM GPUs)")
    args = parser.parse_args()

    request_data = args.request.read_text(encoding="utf-8")
    request_object = json.loads(request_data)
    if args.rag_context:
        rag = args.rag_context.read_text(encoding="utf-8", errors="replace")
    else:
        if not args.rag_database.is_file():
            print(f"RAG database missing: {args.rag_database}", file=sys.stderr)
            return 2
        query = args.rag_query or (
            f"{request_object.get('device', '')} {request_object.get('dimensionality', '')} "
            "Sentaurus Process MOS gate oxide implant spacer source drain contact struct tdr "
            "Sentaurus Device electrode physics solve quasistationary current"
        )
        rows = retrieve(args.rag_database, query, max(1, min(args.rag_limit, 30)), args.rag_tool)
        if not rows:
            print("RAG retrieval returned no context", file=sys.stderr)
            return 2
        rag = as_markdown(rows, query)
    prompt = f"{SYSTEM}\n\nDEVICE REQUEST:\n{request_data}\n\nRAG EXCERPTS:\n{rag}\n"
    payload = json.dumps({
        "model": args.model, "prompt": prompt, "stream": False, "format": "json",
        "options": {"temperature": 0.1, "num_predict": 600, "num_gpu": args.num_gpu},
    }).encode()
    req = urllib.request.Request(args.url, data=payload, headers={"Content-Type": "application/json"})

    try:
        with urllib.request.urlopen(req, timeout=args.timeout) as response:
            result = json.loads(response.read().decode())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"Qwen/Ollama request failed: {exc}", file=sys.stderr)
        return 2

    raw = result.get("response", "{}")
    try:
        proposal = json.loads(raw)
    except json.JSONDecodeError:
        proposal = {"status": "INVALID_JSON_FROM_MODEL", "raw_response": raw}

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(proposal, indent=2), encoding="utf-8")
    print(args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
