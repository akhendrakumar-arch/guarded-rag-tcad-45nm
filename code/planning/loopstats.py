"""Summary of the closed-loop comparison; used by edit7.py, loopfig.py and response.py."""
import json,statistics as st
B="/home/student/Documents/tcad/revision_R1/"
X=[json.loads(l) for l in open(B+"results/closed_loop.jsonl")]
LLM=[x for x in X if x["method"].startswith("llm")]; COMPLETE=len(LLM)==4
def best(x): return min([h["objective"] for h in x["steps"]] or [10.0])
def G(m,d): return [x for x in X if x["method"]==m and x["device"]==d]
def summ(m,d):
    g=G(m,d)
    if not g: return None
    b=[best(x) for x in g]; H=[h for x in g for h in x["steps"]]; A=[a for x in g for a in x.get("attempts",[])]
    return dict(n=len(g),best=b,med=st.median(b),lo=min(b),hi=max(b),loose=sum(any(h["loose"] for h in x["steps"]) for x in g),strict=sum(any(h["strict"] for h in x["steps"]) for x in g),sims=len(H)/len(g),nov=sum(h["objective"]>=10 for h in H),attempts=len(A),rejected=sum(bool(a["errors"]) for a in A),dup=sum(any("already simulated" in e for e in a["errors"]) for a in A),lat=st.mean([a["latency_s"] for a in A]) if A else 0)
if __name__=="__main__":
    print("complete",COMPLETE,len(X))
    for d in("nmos","pmos"):
        for m in("random","sobol","gpbo","llm_rag","llm_norag"): print(d,m,summ(m,d))
