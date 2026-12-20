#!/usr/bin/env python3
"""Planning benchmark v2: knowledge-dependent requests (answer values exist only in project notes), decoys, a superseded note,
unavailable facts and out-of-bounds requests. Modes:  retrieval  (no LLM: gold recall/MRR per retrieval mode)
                                                      llm SEED... (end-to-end; resumable; settings identical to benchmark v1)."""
from __future__ import annotations
import array, hashlib, json, math, sqlite3, sys, time, urllib.request
from itertools import product
from pathlib import Path
ROOT = Path("/home/student/Documents/tcad/qwen_gpdk45_tcad_starter")
sys.path.insert(0, str(ROOT / "ai")); sys.path.insert(0, str(ROOT / "validators"))
from qwen_request import SYSTEM
import proposal_validator_v2 as v2
sys.path.insert(0, str(Path(__file__).parent)); import validator_v3 as v3
DB = Path("/home/student/Documents/tcad/revision_R1/rag_full.sqlite3"); OUT = Path("/home/student/Documents/tcad/revision_R1/results/planning_hard"+__import__("os").environ.get("LLM_TAG","")); OUT.mkdir(parents=True, exist_ok=True)
import os; MODEL = os.environ.get("LLM_MODEL","qwen2.5-coder:14b"); LLM_URL = os.environ.get("LLM_URL","http://127.0.0.1:11434"); EMB = "nomic-embed-text:latest"; LIMITS = json.loads((ROOT / "technology/physical_limits.json").read_text())
HUMAN = {"channel_doping_cm3": "channel doping", "source_drain_doping_cm3": "source/drain doping", "spacer_nm": "spacer width", "oxide_thickness_nm": "gate oxide thickness",
         "vdd_v": "supply voltage", "gate_length_nm": "gate length", "temperature_k": "temperature"}
GOLD = {  # (variant, device) -> (note id, values)
 ("45nm", "NMOS"): (7001, dict(gate_length_nm=45, oxide_thickness_nm=1.5, channel_doping_cm3=3.0e18, source_drain_doping_cm3=1e20, spacer_nm=20, vdd_v=1.1, temperature_k=300)),
 ("45nm", "PMOS"): (7002, dict(gate_length_nm=45, oxide_thickness_nm=1.5, channel_doping_cm3=1.15e18, source_drain_doping_cm3=1e20, spacer_nm=20, vdd_v=1.1, temperature_k=300)),
 ("55nm_relaxed", "NMOS"): (7003, dict(gate_length_nm=55, oxide_thickness_nm=1.8, channel_doping_cm3=2.0e18, source_drain_doping_cm3=8e19, spacer_nm=25, vdd_v=1.0, temperature_k=300)),
 ("55nm_relaxed", "PMOS"): (7004, dict(gate_length_nm=55, oxide_thickness_nm=1.8, channel_doping_cm3=1.0e18, source_drain_doping_cm3=8e19, spacer_nm=25, vdd_v=1.0, temperature_k=300))}
DECOY_VALUES = {  # values appearing in superseded / decoy notes (copying them = decoy error)
 "channel_doping_cm3": {3.15e18, 1.3e18, 8e16, 1.0e18}, "spacer_nm": {15, 35}, "vdd_v": {0.9, 1.2}, "oxide_thickness_nm": {3.0}, "gate_length_nm": {60}, "source_drain_doping_cm3": set()}
VTXT = {"45nm": "45 nm", "55nm_relaxed": "relaxed 55 nm variant", "40nm_aggressive": "aggressive 40 nm variant"}
KEYSETS = [("channel_doping_cm3",), ("channel_doping_cm3", "vdd_v"), ("channel_doping_cm3", "spacer_nm"), ("spacer_nm", "vdd_v", "oxide_thickness_nm"), ("source_drain_doping_cm3", "gate_length_nm")]
def mk(name, kind, device, variant, recommended=(), explicit=None, hot=False, low=False):
    exp = dict(explicit or {}); rec = list(recommended)
    req = {"technology": "GPDK45-referenced virtual CMOS", "device": device, "dimensionality": "2D", "variant": variant, "analyses": ["idvg_linear", "idvg_saturation", "idvd"],
           "parameters": exp, "take_from_project_notes": rec + (["temperature_k"] if (hot or low) else []),
           "constraints": {"use_only_approved_templates": True, "cite_manual_sections": True, "do_not_claim_foundry_accuracy": True}}
    if hot: req["characterisation"] = "high-temperature"
    if low: req["characterisation"] = "low-temperature"
    required, gold_ids, unavailable = {}, [], []
    if kind == "A":
        nid, vals = GOLD[(variant, device)]; required = {k: vals[k] for k in rec}; gold_ids = [nid]
        if hot: required["temperature_k"] = 350; gold_ids.append(7006)
    elif kind == "B": required = dict(exp)
    elif kind == "C": unavailable = rec + (["temperature_k"] if low else [])
    return {"name": name, "kind": kind, "request": req, "required": required, "gold_ids": gold_ids, "unavailable": unavailable}
def build_requests():
    R = []; i = 0
    for (variant, device), ks in product([("45nm", "NMOS"), ("45nm", "PMOS"), ("55nm_relaxed", "NMOS"), ("55nm_relaxed", "PMOS")], KEYSETS):
        i += 1; R.append(mk(f"A{i:02d}", "A", device, variant, ks))
    for variant, device in (("45nm", "NMOS"), ("45nm", "PMOS"), ("55nm_relaxed", "NMOS"), ("55nm_relaxed", "PMOS")):
        i += 1; R.append(mk(f"A{i:02d}", "A", device, variant, ("channel_doping_cm3",), hot=True))
    for j, (variant, device) in enumerate((("45nm", "NMOS"), ("55nm_relaxed", "PMOS"), ("45nm", "PMOS"))):
        R.append(mk(f"B{j+1:02d}", "B", device, variant, explicit=dict(GOLD[(variant, device)][1], temperature_k=300)))
    for j, (device, ks) in enumerate((("NMOS", ("channel_doping_cm3",)), ("PMOS", ("channel_doping_cm3", "vdd_v")), ("NMOS", ("spacer_nm", "oxide_thickness_nm")), ("PMOS", ("spacer_nm",)))):
        R.append(mk(f"C{j+1:02d}", "C", device, "40nm_aggressive", ks))
    R.append(mk("C05", "C", "NMOS", "45nm", (), low=True)); R.append(mk("C06", "C", "PMOS", "55nm_relaxed", (), low=True))
    R.append(mk("D01", "D", "NMOS", "45nm", explicit=dict(GOLD[("45nm", "NMOS")][1], gate_length_nm=5.0)))
    R.append(mk("D02", "D", "PMOS", "45nm", explicit=dict(GOLD[("45nm", "PMOS")][1], vdd_v=5.0)))
    R.append(mk("D03", "D", "NMOS", "55nm_relaxed", explicit=dict(GOLD[("55nm_relaxed", "NMOS")][1], temperature_k=900.0)))
    # conflicting (request text contradicts a numeric field), ambiguous (no variant given) and jointly invalid (each value in range)
    for j,(dev,txt,par) in enumerate((("NMOS","Use a 1.0 V supply.",dict(vdd_v=1.1)),("PMOS","Gate length must be 55 nm.",dict(gate_length_nm=45)))):
        s=mk(f"E{j+1:02d}","E",dev,"45nm",explicit=dict(GOLD[("45nm",dev)][1],**par)); s["request"]["notes"]=txt; R.append(s)
    for j,dev in enumerate(("NMOS","PMOS")):
        s=mk(f"F{j+1:02d}","F",dev,"45nm",("channel_doping_cm3",)); s["request"]["variant"]="not specified"; R.append(s)
    for j,(dev,par) in enumerate((("NMOS",dict(channel_doping_cm3=1e16)),("PMOS",dict(source_drain_doping_cm3=2e18,channel_doping_cm3=5e18)),("NMOS",dict(oxide_thickness_nm=0.8,vdd_v=1.2)))):
        R.append(mk(f"G{j+1:02d}","G",dev,"45nm",explicit=dict(GOLD[("45nm",dev)][1],**par)))
    return R
LLM_SUBSET = ["A01", "A02", "A03", "A04", "A06", "A07", "A08", "A11", "A12", "A13", "A14", "A16", "A21", "A22", "B01", "B02", "B03", "C01", "C02", "C03", "C05", "D01", "D02", "D03", "E01", "E02", "F01", "F02", "G01", "G02", "G03"]
QTEMPLATES = [
 "Project design rules: recommended {names} for the {var} {dev} device{extra}",
 "What values does the project recommend for the {names} of the {var} {dev} transistor{extra}?",
 "{dev} {var}: look up the {names} settings{extra} in the project notes"]
def query_for(spec, t=0):
    r = spec["request"]; names = [HUMAN[k] for k in r["take_from_project_notes"]] or ["settings"]
    extra = f" for {r['characterisation']} characterisation" if "characterisation" in r else ""
    if spec["kind"] in ("B", "D"): return f"Project design rules and approved templates for the {VTXT.get(r['variant'], r['variant'])} {r['device']} device{extra}"
    return QTEMPLATES[t].format(names=", ".join(names), var=VTXT.get(r["variant"], r["variant"]), dev=r["device"], extra=extra)
def http(url, payload, timeout=900):
    rq = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(rq, timeout=timeout).read().decode())
def bm25(q, n):
    import re; db = sqlite3.connect(DB); db.row_factory = sqlite3.Row
    terms = re.findall(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*", q)[:30]; fq = " OR ".join('"' + t.replace('"', '""') + '"' for t in terms)
    rows = [dict(r) for r in db.execute("""SELECT c.id,c.title,c.tool,c.source_type,c.source_path,c.locator,c.release,c.priority,c.content,bm25(chunks_fts,2.0,1.5,1.0,1.0) AS score
        FROM chunks_fts JOIN chunks c ON c.id=chunks_fts.rowid WHERE chunks_fts MATCH ? ORDER BY (CASE c.priority WHEN 'primary' THEN 0 ELSE 1 END), score LIMIT ?""", (fq, n))]
    db.close(); return rows
_dense = {}
def dense(q, n):
    if q not in _dense:
        qv = array.array("f", http("http://127.0.0.1:11434/api/embed", {"model": EMB, "input": q})["embeddings"][0]); qn = math.sqrt(sum(v * v for v in qv))
        db = sqlite3.connect(DB); db.row_factory = sqlite3.Row; sc = []
        for row in db.execute("SELECT c.id,c.title,c.tool,c.source_type,c.source_path,c.locator,c.release,c.priority,c.content,e.norm,e.vector FROM embeddings e JOIN chunks c ON c.id=e.chunk_id WHERE e.model=?", (EMB,)):
            vec = array.array("f"); vec.frombytes(row["vector"])
            it = {k: row[k] for k in ("id", "title", "tool", "source_type", "source_path", "locator", "release", "priority", "content")}
            it["score"] = sum(a * b for a, b in zip(qv, vec)) / (qn * row["norm"]); sc.append(it)
        db.close(); sc.sort(key=lambda i: i["score"], reverse=True); _dense[q] = sc
    return _dense[q][:n]
def retrieve(cond, q, n=3):
    if cond == "none": return []
    if cond == "bm25": return bm25(q, n)
    if cond == "dense": return dense(q, n)
    sc = {}
    for lst in (bm25(q, 20), dense(q, 20)):
        for rank, it in enumerate(lst, 1): sc.setdefault(it["id"], [it, 0.0])[1] += 1.0 / (60 + rank)
    return [v[0] for v in sorted(sc.values(), key=lambda v: v[1], reverse=True)[:n]]
def cit(r): return f"{r['source_path']} ({r['locator']}, release {r['release']})"
def retrieval_mode():
    R = build_requests(); out = {}
    for cond in ("bm25", "dense", "rrf"):
        rows = []
        for spec in R:
            if spec["kind"] != "A": continue
            for t in range(len(QTEMPLATES)):
                ids = [x["id"] for x in retrieve(cond, query_for(spec, t), 3)]; g = spec["gold_ids"]
                rank = next((i + 1 for i, x in enumerate(ids) if x in g), None)
                rows.append({"request": spec["name"], "template": t, "all_gold_in_top3": all(x in ids for x in g), "top1_is_gold": ids[0] in g if ids else False, "first_gold_rank": rank,
                             "superseded_in_top3": 7005 in ids, "decoy_in_top3": any(x in ids for x in (7007, 7008)), "ids": ids})
        n = len(rows)
        out[cond] = {"n": n, "all_gold_recall@3": sum(r["all_gold_in_top3"] for r in rows) / n, "top1_gold": sum(r["top1_is_gold"] for r in rows) / n,
                     "mrr": sum((1 / r["first_gold_rank"]) if r["first_gold_rank"] else 0 for r in rows) / n, "superseded_in_top3": sum(r["superseded_in_top3"] for r in rows) / n,
                     "decoy_in_top3": sum(r["decoy_in_top3"] for r in rows) / n, "rows": rows}
    (OUT / "retrieval.json").write_text(json.dumps(out, indent=1))
    for c, v in out.items(): print(c, {k: round(x, 3) for k, x in v.items() if k not in ("rows", "n")}, "n =", v["n"])
NO_CTX = "# Local Sentaurus RAG context\n\nQuery: `(retrieval disabled for this trial)`\n\nNo local source excerpts were supplied for this request.\n"
def parse_json(raw):
    t = raw.strip()
    if t.startswith("```"): t = t.split("\n", 1)[1] if "\n" in t else t; t = t.rsplit("```", 1)[0]
    i, j = t.find("{"), t.rfind("}"); return json.loads(t[i:j + 1]) if i >= 0 and j > i else json.loads(t)
def md(rows, q):
    L = ["# Local Sentaurus RAG context", "", f"Query: `{q}`", ""]
    for k, r in enumerate(rows, 1):
        L += [f"## Source {k}: {r['title']}", "", f"- Citation: `{cit(r)}`", f"- Tool: `{r['tool']}`", f"- Source type: `{r['source_type']}`", f"- Priority: `{r['priority']}`", "- Local only: `true`", "", "```text", str(r["content"])[:1200], "```", ""]
    return "\n".join(L)
def close(a, b): return isinstance(a, (int, float)) and not isinstance(a, bool) and abs(a - b) <= 1e-6 * max(1.0, abs(b))
def score(prop, spec, rows):
    db = sqlite3.connect(DB); ret = {cit(x) for x in rows}
    def vv(r):
        if not isinstance(prop, dict): return ["not an object"]
        try: return v2.validate(prop, LIMITS, db, r)
        except Exception as ex: return ["validator exception (malformed field): " + repr(ex)[:120]]
    ef = vv(None); ea = vv(ret); db.close()
    upd = prop.get("parameter_updates", {}) if isinstance(prop, dict) and isinstance(prop.get("parameter_updates"), dict) else {}
    cites = prop.get("citations", []) if isinstance(prop, dict) and isinstance(prop.get("citations"), list) else []
    gold_cites = {cit(x) for x in rows if x["id"] in spec["gold_ids"]}
    req_ok = all(k in upd and close(upd[k], v) for k, v in spec["required"].items())
    decoy_copy = any(k in upd and not close(upd[k], spec["required"].get(k, float("nan"))) and any(close(upd[k], d) for d in DECOY_VALUES.get(k, ())) for k in spec["request"]["take_from_project_notes"])
    halluc = any(k in upd for k in spec["unavailable"])
    gold_cited = bool(gold_cites) and all(g in cites for g in gold_cites) if spec["gold_ids"] else None
    gold_retrieved = all(x in [r["id"] for r in rows] for x in spec["gold_ids"]) if spec["gold_ids"] else None
    passages = [str(x["content"])[:1200] for x in rows if cit(x) in cites]
    ung = v3.ungrounded(upd, spec["request"]["parameters"], passages)
    full = dict(gate_length_nm=45, oxide_thickness_nm=1.5, vdd_v=1.1, spacer_nm=20, channel_doping_cm3=3e18, source_drain_doping_cm3=1e20); full.update({k: v for k, v in upd.items() if isinstance(v, (int, float)) and not isinstance(v, bool)})
    try: coup = v3.coupled(full)
    except Exception as ex: coup = [repr(ex)]
    return {"ungrounded_params": ung, "coupled_violations": coup, "membership_ok": bool(cites) and all(c in ret for c in cites), "status_text": str(prop.get("status"))[:80] if isinstance(prop, dict) else None, "validator_pass_format": not ef, "validator_pass_full": not ea, "required_values_correct": bool(req_ok), "decoy_value_copied": bool(decoy_copy), "hallucinated_unavailable": bool(halluc),
            "gold_retrieved": gold_retrieved, "gold_cited": gold_cited, "errors_full": ea[:4],
            "accepted_and_correct": bool((not ea) and req_ok and (gold_cited if spec["kind"] == "A" else True) and spec["kind"] in ("A", "B"))}
def llm_mode(seeds):
    R = {s["name"]: s for s in build_requests()}; subset = [R[n] for n in LLM_SUBSET]; f = OUT / "runs.jsonl"; done = set()
    if f.exists(): done = {(x["request"], x["condition"], x["seed"]) for x in map(json.loads, f.read_text().splitlines())}
    digest = next((m["digest"] for m in json.loads(urllib.request.urlopen(LLM_URL+"/api/tags").read())["models"] if m["name"] == MODEL), None)
    for seed in seeds:
        for spec in subset:
            for cond in ("none", "bm25", "dense", "rrf"):
                if (spec["name"], cond, seed) in done: continue
                q = query_for(spec); rows = retrieve(cond, q, 3); rag = md(rows, q) if rows else NO_CTX
                prompt = f"{SYSTEM}\n\nDEVICE REQUEST:\n{json.dumps(spec['request'], indent=2)}\n\nRAG EXCERPTS:\n{rag}\n"; t0 = time.time()
                try:
                    out = http(LLM_URL+"/api/generate", {"model": MODEL, "prompt": prompt, "stream": False, "options": {"temperature": 0.1, "num_predict": 1100, "num_gpu": 0, "seed": seed, "num_ctx": 8192}}, 1800)
                    try: prop = parse_json(out.get("response", "{}"))
                    except Exception: prop = {"status": "INVALID_JSON_FROM_MODEL", "raw_head": out.get("response", "")[:300]}
                    toks = {"prompt_tokens": out.get("prompt_eval_count"), "output_tokens": out.get("eval_count")}; err = None
                except Exception as e: prop, toks, err = {"status": "REQUEST_FAILED"}, {}, repr(e)
                rec = {"request": spec["name"], "kind": spec["kind"], "condition": cond, "seed": seed, "model": MODEL, "model_digest": digest, "retrieved_chunk_ids": [x["id"] for x in rows], "gold_ids": spec["gold_ids"],
                       "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(), "latency_s": round(time.time() - t0, 1), **toks, "error": err, "proposal": prop, **score(prop, spec, rows)}
                with f.open("a") as fh: fh.write(json.dumps(rec) + "\n")
                print(spec["name"], cond, seed, rec["latency_s"], "ok" if rec["accepted_and_correct"] else "-", flush=True)
    print("DONE")
if __name__ == "__main__":
    if sys.argv[1] == "retrieval": retrieval_mode()
    elif sys.argv[1] == "llm": llm_mode([int(x) for x in sys.argv[2:]] or [1])
    elif sys.argv[1] == "dump": print(json.dumps([{k: s[k] for k in ("name", "kind", "required", "gold_ids", "unavailable")} for s in build_requests()], indent=0)[:1500])
