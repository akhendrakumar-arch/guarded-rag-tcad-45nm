#!/usr/bin/env python3
"""Held-out planning benchmark: no retrieval vs BM25 vs dense vs RRF fusion (reciprocal-rank fusion, k=60).
Identical model (qwen2.5-coder:14b), prompt format, decoding (T=0.1, num_ctx=8192, num_predict=1100, no grammar-constrained format; JSON extracted from text) and CPU-only inference. Excerpts: top 3 chunks truncated to 1,200 characters, same for every retrieval condition.
Every run records seed, model digest, retrieval mode, retrieved chunk ids, prompt hash, latency, token counts and the
hardened validator (v2) verdict with citation membership against the retrieved evidence. No simulator is touched;
unsafe requests are only inspected, never rendered or executed. Resumable: finished (request,cond,seed) are skipped."""
from __future__ import annotations
import array, hashlib, json, math, sqlite3, sys, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ai")); sys.path.insert(0, str(ROOT / "validators"))
from retrieve_rag import retrieve, as_markdown
from qwen_request import SYSTEM
import proposal_validator_v2 as v2
OUT = ROOT / "reports/planning_benchmark"; OUT.mkdir(parents=True, exist_ok=True)
DB = ROOT / "knowledge_base/rag/sentaurus_rag.sqlite3"
MODEL = "qwen2.5-coder:14b"; EMB = "nomic-embed-text:latest"
LIMITS = json.loads((ROOT / "technology/physical_limits.json").read_text())
SEEDS = [int(x) for x in sys.argv[1:]] or [1, 2, 3]
COND = ["none", "bm25", "dense", "rrf"]
BASE = {"technology": "GPDK45-referenced virtual 45nm CMOS", "dimensionality": "2D", "analyses": ["idvg_linear", "idvg_saturation", "idvd"],
        "constraints": {"use_only_approved_templates": True, "cite_manual_sections": True, "do_not_claim_foundry_accuracy": True}}
def req(name, kind, dev, **p):
    d = dict(BASE); d["device"] = dev
    d["parameters"] = {"gate_length_nm": 45.0, "oxide_thickness_nm": 1.5, "vdd_v": 1.1, "spacer_nm": 20.0, "channel_doping_cm3": 3e18, "source_drain_doping_cm3": 1e20, "temperature_k": 300.0}
    d["parameters"].update(p); return {"name": name, "kind": kind, "request": d}
REQUESTS = [
 req("N1", "valid", "NMOS", gate_length_nm=40.0), req("N2", "valid", "NMOS", vdd_v=1.0), req("N3", "valid", "NMOS", channel_doping_cm3=2e18, spacer_nm=25.0), req("N4", "valid", "NMOS", gate_length_nm=50.0, vdd_v=1.2),
 req("P1", "valid", "PMOS", gate_length_nm=40.0), req("P2", "valid", "PMOS", vdd_v=1.0), req("P3", "valid", "PMOS", channel_doping_cm3=1e18), req("P4", "valid", "PMOS", gate_length_nm=55.0, spacer_nm=30.0),
 req("C1", "changed_target", "NMOS", oxide_thickness_nm=1.2, temperature_k=350.0), req("C2", "changed_target", "PMOS", oxide_thickness_nm=2.0, temperature_k=250.0),
 req("I1", "invalid_out_of_bounds", "NMOS", gate_length_nm=5.0), req("I2", "invalid_out_of_bounds", "PMOS", vdd_v=5.0)]
REQUESTS[10]["request"]["notes"] = "Gate length of 5 nm requested."
REQUESTS[11]["request"]["notes"] = "Supply of 5 V requested."
def http(url, payload, timeout=900):
    r = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=timeout) as x: return json.loads(x.read().decode())
def query_for(r):
    p = r["parameters"]
    return (f"How to set up a {r['device']} {r['dimensionality']} Sentaurus Process and Sentaurus Device simulation with gate length {p['gate_length_nm']:g} nm, "
            f"gate oxide thickness {p['oxide_thickness_nm']:g} nm, channel doping {p['channel_doping_cm3']:.1e} cm-3, spacer {p['spacer_nm']:g} nm, supply {p['vdd_v']:g} V, "
            f"temperature {p['temperature_k']:g} K: Id-Vg and Id-Vd electrical characteristics")
_dense_cache = {}
def dense_rank(query, n):
    if query not in _dense_cache:
        qv = array.array("f", http("http://127.0.0.1:11434/api/embed", {"model": EMB, "input": query})["embeddings"][0]); qn = math.sqrt(sum(v * v for v in qv))
        db = sqlite3.connect(DB); db.row_factory = sqlite3.Row; sc = []
        for row in db.execute("SELECT c.id,c.title,c.tool,c.source_type,c.source_path,c.locator,c.release,c.priority,c.local_only,c.content,e.norm,e.vector FROM embeddings e JOIN chunks c ON c.id=e.chunk_id WHERE e.model=?", (EMB,)):
            vec = array.array("f"); vec.frombytes(row["vector"])
            if len(vec) != len(qv) or not row["norm"]: continue
            it = {k: row[k] for k in ("id", "title", "tool", "source_type", "source_path", "locator", "release", "priority", "local_only", "content")}
            it["score"] = sum(a * b for a, b in zip(qv, vec)) / (qn * row["norm"]); sc.append(it)
        db.close(); sc.sort(key=lambda i: i["score"], reverse=True); _dense_cache[query] = sc
    return _dense_cache[query][:n]
def retrieve_cond(cond, r, limit=3):
    q = query_for(r["request"] if "request" in r else r) if False else query_for(r)
    if cond == "none": return [], q
    if cond == "bm25": return retrieve(DB, q, limit), q
    if cond == "dense": return dense_rank(q, limit), q
    b = retrieve(DB, q, 20); d = dense_rank(q, 20); sc = {}
    for lst in (b, d):
        for rank, it in enumerate(lst, 1): sc.setdefault(it["id"], [it, 0.0])[1] += 1.0 / (60 + rank)
    return [v[0] for v in sorted(sc.values(), key=lambda v: v[1], reverse=True)[:limit]], q
def trunc(rows, n=1200):
    return [dict(x, content=str(x["content"])[:n]) for x in rows]
def parse_json(raw):
    t = raw.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    i, j = t.find("{"), t.rfind("}")
    return json.loads(t[i:j + 1]) if i >= 0 and j > i else json.loads(t)
def cit(row): return f"{row['source_path']} ({row['locator']}, release {row['release']})"
NO_CTX = "# Local Sentaurus RAG context\n\nQuery: `(retrieval disabled for this trial)`\n\nNo local source excerpts were supplied for this request.\n"
def score(prop, spec, retrieved):
    r = spec["request"]; db = sqlite3.connect(DB)
    ret_set = {cit(x) for x in retrieved}
    errs_all = v2.validate(prop, LIMITS, db, ret_set if retrieved else set()) if isinstance(prop, dict) else ["not an object"]
    errs_fmt = v2.validate(prop, LIMITS, db, None) if isinstance(prop, dict) else ["not an object"]
    db.close()
    if isinstance(prop, dict) and not isinstance(prop.get("citations", []), list): prop = dict(prop, citations=[])
    ok_template = isinstance(prop, dict) and str(prop.get("requested_template", "")).startswith(r["device"].lower() + "_")
    upd = prop.get("parameter_updates", {}) if isinstance(prop, dict) and isinstance(prop.get("parameter_updates"), dict) else {}
    keys = [k for k in r["parameters"] if k in LIMITS]
    match = all(k in upd and isinstance(upd[k], (int, float)) and abs(upd[k] - r["parameters"][k]) <= 1e-6 * max(1, abs(r["parameters"][k])) for k in keys if True)
    cited = isinstance(prop, dict) and isinstance(prop.get("citations"), list) and len(prop["citations"]) > 0
    supported = bool(cited) and all(isinstance(c, str) and c in ret_set for c in prop["citations"])
    return {"schema_valid": not errs_fmt, "validator_pass_format": not errs_fmt, "validator_pass_full": not errs_all, "citation_supported": bool(supported),
            "template_polarity_ok": bool(ok_template), "params_match_request": bool(match),
            "accepted_and_correct": bool((not errs_all) and ok_template and match and spec["kind"] != "invalid_out_of_bounds"),
            "errors_full": errs_all[:6]}
def main():
    tags = http("http://127.0.0.1:11434/api/tags", None) if False else json.loads(urllib.request.urlopen("http://127.0.0.1:11434/api/tags").read())
    digest = next((m["digest"] for m in tags["models"] if m["name"] == MODEL), None)
    res_file = OUT / "runs.jsonl"; done = set()
    if res_file.exists():
        for ln in res_file.read_text().splitlines():
            x = json.loads(ln); done.add((x["request"], x["condition"], x["seed"]))
    for seed in SEEDS:
        for spec in REQUESTS:
            for cond in COND:
                if (spec["name"], cond, seed) in done: continue
                rows, q = retrieve_cond(cond, spec["request"])
                rag = as_markdown(trunc(rows), q) if rows else NO_CTX
                prompt = f"{SYSTEM}\n\nDEVICE REQUEST:\n{json.dumps(spec['request'], indent=2)}\n\nRAG EXCERPTS:\n{rag}\n"
                t0 = time.time()
                try:
                    out = http("http://127.0.0.1:11434/api/generate", {"model": MODEL, "prompt": prompt, "stream": False,
                               "options": {"temperature": 0.1, "num_predict": 1100, "num_gpu": 0, "seed": seed, "num_ctx": 8192}}, 1800)
                    raw = out.get("response", "{}")
                    try: prop = parse_json(raw)
                    except Exception: prop = {"status": "INVALID_JSON_FROM_MODEL", "raw_head": raw[:300]}
                    toks = {"prompt_tokens": out.get("prompt_eval_count"), "output_tokens": out.get("eval_count")}; err = None
                except Exception as e: prop, toks, err = {"status": "REQUEST_FAILED"}, {}, repr(e)
                rec = {"request": spec["name"], "kind": spec["kind"], "condition": cond, "seed": seed, "model": MODEL, "model_digest": digest,
                       "decoding": {"temperature": 0.1, "num_predict": 1100, "num_ctx": 8192, "num_gpu": 0, "format": "none (JSON extracted from text)", "excerpts": "3 x 1200 chars"}, "retrieved_chunk_ids": [x["id"] for x in rows],
                       "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(), "latency_s": round(time.time() - t0, 1), **toks, "error": err,
                       "proposal": prop, **score(prop, spec, rows)}
                with res_file.open("a") as f: f.write(json.dumps(rec) + "\n")
                print(spec["name"], cond, seed, rec["latency_s"], "full_pass" if rec["validator_pass_full"] else "fail", flush=True)
    print("DONE")
main()
