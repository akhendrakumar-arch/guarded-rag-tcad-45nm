"""Hybrid: Qwen proposes the first 4 points, Bayesian search (same GP/EI code, same bounds and budget of 10) chooses the remaining 6.
Qwen's first 4 points are taken from the closed-loop runs (results/closed_loop.jsonl); they were already simulated with the same deck, so their results are reused.
Compared with plain Bayesian search, which starts from 4 random points. Output: results/closed_loop_hybrid.jsonl"""
import json,math,sys
import numpy as np
import closed_loop as C
from concurrent.futures import ThreadPoolExecutor
C.OUT=C.R/"results/closed_loop_hybrid.jsonl"
Q={(x["method"],x["device"]):x for x in map(json.loads,(C.R/"results/closed_loop.jsonl").read_text().splitlines()) if x["method"] in("llm_rag","llm_norag")}
def hyb(j):
    src,dev,seed=j; rng=np.random.default_rng(1000+seed); H=[dict(s,reused_from=src) for s in Q[(src,dev)]["steps"][:4]]
    while len(H)<C.N:
        u=C.gp(np.array([C.to_u(h["params"]) for h in H]),np.array([math.log(max(h["objective"],1e-3)) for h in H]),rng)
        H.append(C.sim(dev,C.from_u(u),f"hyb_{src}_{dev}_s{seed}_{len(H)}"))
    C.save(dict(method="hybrid_"+src,device=dev,seed=seed,steps=H)); print("hybrid",src,dev,seed,[round(h["objective"],2) for h in H],flush=True)
if __name__=="__main__":
    D=C.done(); J=[(s,d,k) for k in range(1,6) for d in("nmos","pmos") for s in("llm_rag","llm_norag") if ("hybrid_"+s,d,k) not in D]
    with ThreadPoolExecutor(8) as x: list(x.map(hyb,J))
    print("DONE")
