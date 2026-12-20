"""Closed loop: proposal -> validator -> template render -> Sentaurus -> metrics -> next proposal; and baselines with the same bounds, budget and objective.
usage: closed_loop.py baselines | llm"""
import sys,json,math,hashlib,time,sqlite3,urllib.request,re,os
LLM_MODEL=os.environ.get("LLM_MODEL","qwen2.5-coder:14b"); LLM_URL=os.environ.get("LLM_URL","http://127.0.0.1:11434"); TAG=os.environ.get("LLM_TAG","")
from tcadlib import *
import validator_v3 as v3; v2=v3.v2
import numpy as np
from concurrent.futures import ThreadPoolExecutor
B={"channel_doping_cm3":(1.0e18,5.0e18),"gate_oxidation_time_min":(0.05,1.0),"spacer_nm":(10.,30.)}; KEYS=list(B); LOG={"channel_doping_cm3","gate_oxidation_time_min"}
N=10; OUT=R/f"results/closed_loop{TAG}.jsonl"; SD=dict(step=.025)
STRICT=dict(vth=.05,ion=.15,ioff=.5)
def from_u(u): return {k:float(math.exp(math.log(a)+x*(math.log(b)-math.log(a))) if k in LOG else a+x*(b-a)) for x,(k,(a,b)) in zip(u,B.items())}
def to_u(p): return [ (math.log(p[k]/a)/math.log(b/a)) if k in LOG else (p[k]-a)/(b-a) for k,(a,b) in B.items()]
def sim(dev,p,tag):
    r=run(f"loop/{tag}",dev,SD,dop=p["channel_doping_cm3"],tox=p["gate_oxidation_time_min"],spacer=p["spacer_nm"])
    e=r.get("errors",{}); m=r.get("metrics",{}); obj=e.get("minimax")
    if obj is None: obj=10.0   # failed run or no threshold crossing
    strict=bool("vth" in e and all(e[k]<=v for k,v in STRICT.items())); return dict(params=p,metrics=m,errors=e,objective=obj,loose=bool(e.get("pass")),strict=strict,wall_s=r.get("wall_s"),error=r.get("error"),deck_sha=hashlib.sha256((R/"runs/loop"/tag/"sprocess.cmd").read_bytes()).hexdigest()[:16])
def save(x):
    with OUT.open("a") as f: f.write(json.dumps(x)+"\n")
def done(): return {(x["method"],x["device"],x["seed"]) for x in map(json.loads,OUT.read_text().splitlines())} if OUT.exists() else set()
def base(j):
    meth,dev,seed=j; rng=np.random.default_rng(1000+seed); H=[]
    if meth=="sobol":
        from scipy.stats import qmc; U=qmc.Sobol(3,seed=1000+seed).random(N)
    for i in range(N):
        if meth=="random": u=rng.random(3)
        elif meth=="sobol": u=U[i]
        elif i<4: u=rng.random(3)
        else: u=gp(np.array([to_u(h["params"]) for h in H]),np.array([math.log(max(h["objective"],1e-3)) for h in H]),rng)
        H.append(sim(dev,from_u(u),f"{meth}_{dev}_s{seed}_{i}"))
    save(dict(method=meth,device=dev,seed=seed,steps=H)); print(meth,dev,seed,[round(h["objective"],2) for h in H],flush=True)
def gp(X,y,rng):
    """GP (RBF, ML length scale over a grid) + expected improvement on 4096 candidates"""
    from scipy.stats import norm
    mu,sd=y.mean(),y.std()+1e-9; z=(y-mu)/sd; best=None
    for l in (.15,.25,.4,.6,1.0):
        K=np.exp(-((X[:,None]-X[None])**2).sum(-1)/2/l/l)+1e-4*np.eye(len(X)); L=np.linalg.cholesky(K); a=np.linalg.solve(L.T,np.linalg.solve(L,z)); ll=-.5*z@a-np.log(np.diag(L)).sum()
        if best is None or ll>best[0]: best=(ll,l,L,a)
    _,l,L,a=best; C=rng.random((4096,3)); k=np.exp(-((C[:,None]-X[None])**2).sum(-1)/2/l/l); m=k@a; v=np.linalg.solve(L,k.T); s=np.sqrt(np.maximum(1e-9,1-(v**2).sum(0))); g=(z.min()-m)/s
    return C[np.argmax((z.min()-m)*norm.cdf(g)+s*norm.pdf(g))]
SYS="""You plan one TCAD calibration step. Reply with ONE JSON object and nothing else, with exactly these keys: status, assumptions, requested_template, parameter_updates, validation_checks, citations.
status is "success". assumptions and validation_checks are lists with one short plain sentence each. requested_template is {tpl}. parameter_updates contains exactly channel_doping_cm3, gate_oxidation_time_min and spacer_nm as JSON numbers inside the stated bounds. citations is a nonempty list copied exactly from the Citation lines supplied.
Choose the parameters that you expect to bring all three metrics closest to the targets, using the results of earlier simulations. Do not repeat an evaluated point."""
LIMJ=json.loads((P/"technology/physical_limits.json").read_text()); RAG=P/"knowledge_base/rag/sentaurus_rag.sqlite3"  # production corpus: contains no calibration answers
def ret(dev):
    q=f"{dev.upper()} threshold voltage channel doping gate oxide oxidation time spacer effect on drive current and off-state leakage calibration"
    db=sqlite3.connect(RAG); db.row_factory=sqlite3.Row; fq=" OR ".join(f'"{t}"' for t in re.findall(r"\w+",q))
    return [dict(r) for r in db.execute("SELECT c.* FROM chunks_fts JOIN chunks c ON c.id=chunks_fts.rowid WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts,2.0,1.5,1.0,1.0) LIMIT 3",(fq,))]
cit=lambda r:f"{r['source_path']} ({r['locator']}, release {r['release']})"
def ask(prompt,seed):
    rq=urllib.request.Request(LLM_URL+"/api/generate",data=json.dumps({"model":LLM_MODEL,"prompt":prompt,"stream":False,"keep_alive":"2h","options":{"temperature":0.1,"num_predict":500,"num_gpu":0,"seed":seed,"num_ctx":8192}}).encode(),headers={"Content-Type":"application/json"})
    return json.loads(urllib.request.urlopen(rq,timeout=1800).read())
def llm(dev,seed,rag):
    meth=("llm_rag" if rag else "llm_norag")+TAG; rows=ret(dev) if rag else []; db=sqlite3.connect(RAG); t=TGT[dev]; H=[];A=[]; tpl=f"{dev}_sprocess.cmd.tpl"
    ctx="\n\n".join(f"Citation: {cit(r)}\n{r['content'][:1200]}" for r in rows) if rag else "(no documentation supplied; use an empty citations list)"
    for i in range(N):
        tab="\n".join(f"{n+1}. channel_doping_cm3={h['params']['channel_doping_cm3']:.4g}, gate_oxidation_time_min={h['params']['gate_oxidation_time_min']:.4g}, spacer_nm={h['params']['spacer_nm']:.4g} -> |Vth|={('%.4f V'%abs(h['metrics']['vth'])) if 'vth' in h['metrics'] else 'not crossed (device always on or off)'}, Ion={h['metrics'].get('ion',0):.4g}, Ioff={h['metrics'].get('ioff',0):.3g}, worst normalised error={h['objective']:.3f}" for n,h in enumerate(H)) or "none yet"
        pr=f"{SYS.format(tpl=tpl)}\n\nDEVICE: 45 nm {dev.upper()}, VDD 1.1 V\nBOUNDS: "+"; ".join(f"{k} in [{a:g}, {b:g}]" for k,(a,b) in B.items())+f"\nTARGETS: |Vth|={abs(t['vth_v']):.4f} V, Ion={t['ion_a_per_um']:.4g} A/um, Ioff={t['ioff_a_per_um']:.3g} A/um\n\nDOCUMENTATION:\n{ctx}\n\nEARLIER SIMULATIONS:\n{tab}\n"
        fb="";acc=None
        for a in range(3):
            t0=time.time(); o=ask(pr+fb,seed*100+i*10+a); raw=o.get("response","")
            try: p=json.loads(raw[raw.find("{"):raw.rfind("}")+1])
            except Exception: p=None
            er=v2.validate(p,LIMJ,db,{cit(r) for r in rows} if rag else None) if p else ["not JSON"]
            if not rag: er=[x for x in er if "citation" not in x]
            u=p.get("parameter_updates") if isinstance(p,dict) else None
            if not er:
                if p["requested_template"]!=tpl: er.append("template polarity does not match the request")
                if set(u)!=set(KEYS): er.append("parameter_updates must contain exactly "+", ".join(KEYS))
                else:
                    er+=[f"{k}={u[k]} outside search bounds {B[k]}" for k in KEYS if not B[k][0]<=u[k]<=B[k][1]]
                    if any(all(abs(u[k]-h["params"][k])<=1e-3*abs(h["params"][k]) for k in KEYS) for h in H): er.append("this point was already simulated")
                    if not er: er+=v3.coupled(dict(gate_length_nm=45.,oxide_thickness_nm=1.56,vdd_v=1.1,source_drain_doping_cm3=1e20,channel_doping_cm3=u["channel_doping_cm3"],spacer_nm=u["spacer_nm"]))
            A.append(dict(step=i,attempt=a,latency_s=round(time.time()-t0,1),proposal=p,errors=er,prompt_sha=hashlib.sha256((pr+fb).encode()).hexdigest()[:16]))
            (R/f"results/attempts_{meth}_{dev}_s{seed}.jsonl").open("a").write(json.dumps(A[-1])+"\n")
            if not er: acc={k:float(u[k]) for k in KEYS}; break
            fb=f"\nYOUR LAST REPLY WAS REJECTED BY THE VALIDATOR: {'; '.join(er)[:500]}\nReturn a corrected JSON object.\n"
        if acc is None: H.append(dict(params={k:math.nan for k in KEYS},metrics={},errors={},objective=10.0,loose=False,strict=False,no_proposal=True)); print(meth,dev,seed,i,"no accepted proposal",er,flush=True); H.pop(); continue
        H.append(sim(dev,acc,f"{meth}_{dev}_s{seed}_{i}")); print(meth,dev,seed,i,acc,round(H[-1]["objective"],3),A[-1]["latency_s"],flush=True)
    save(dict(method=meth,device=dev,seed=seed,steps=H,attempts=A,chunk_ids=[r["id"] for r in rows]))
if __name__=="__main__":
    D=done()
    if sys.argv[1]=="baselines":
        J=[(m,d,s) for s in range(1,6) for d in("nmos","pmos") for m in("random","sobol","gpbo") if (m,d,s) not in D]
        with ThreadPoolExecutor(8) as x: list(x.map(base,J))
    else:
        J=[(d,s,r) for s in (1,) for d in("nmos","pmos") for r in(True,False) if (("llm_rag" if r else "llm_norag")+TAG,d,s) not in D]
        for j in J: llm(*j)
    print("DONE")
