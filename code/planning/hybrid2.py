"""Hybrid v2 (paired with plain Bayesian search): the 4 starting points of plain GP-BO (same seed, same random
draws) are kept, except that the first K of them are replaced by Qwen's first K simulated proposals (K = 1 or 2).
Then 6 GP-EI steps with the same code, bounds and budget of 10. Any difference from plain GP-BO is therefore caused
only by the AI points. Random starting points identical to plain GP-BO reuse its simulated results (same deck,
deterministic simulator); Qwen points reuse the closed-loop results. Output: results/closed_loop_hybrid2.jsonl"""
import json, math
import numpy as np
import closed_loop as C
from concurrent.futures import ThreadPoolExecutor
C.OUT = C.R / "results/closed_loop_hybrid2.jsonl"
ALL = [json.loads(l) for l in (C.R / "results/closed_loop.jsonl").read_text().splitlines()]
Q = {(x["method"], x["device"]): x for x in ALL if x["method"] in ("llm_rag", "llm_norag")}
G = {(x["device"], x["seed"]): x for x in ALL if x["method"] == "gpbo"}
def hyb(j):
    k, src, dev, seed = j; rng = np.random.default_rng(1000 + seed)
    U = [rng.random(3) for _ in range(4)]                     # same draws, same rng state as plain GP-BO
    H = [dict(s, reused_from=src) for s in Q[(src, dev)]["steps"][:k]]
    for i in range(k, 4):
        g = G[(dev, seed)]["steps"][i]; assert np.allclose(C.to_u(g["params"]), U[i]), "GP-BO start mismatch"
        H.append(dict(g, reused_from="gpbo"))
    while len(H) < C.N:
        u = C.gp(np.array([C.to_u(h["params"]) for h in H]), np.array([math.log(max(h["objective"], 1e-3)) for h in H]), rng)
        H.append(C.sim(dev, C.from_u(u), f"hyb2_k{k}_{src}_{dev}_s{seed}_{len(H)}"))
    m = f"hybrid{k}_{src}"
    C.save(dict(method=m, device=dev, seed=seed, steps=H)); print(m, dev, seed, [round(h["objective"], 2) for h in H], flush=True)
if __name__ == "__main__":
    D = C.done(); J = [(k, s, d, n) for n in range(1, 6) for d in ("nmos", "pmos") for s in ("llm_norag", "llm_rag") for k in (1, 2) if (f"hybrid{k}_{s}", d, n) not in D]
    with ThreadPoolExecutor(8) as x: list(x.map(hyb, J))
    print("DONE")
