import loopstats as L,matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt,statistics as st
plt.rcParams.update({"font.family":"serif","font.serif":["STIXGeneral"],"mathtext.fontset":"stix","font.size":8,"axes.linewidth":.6,"legend.fontsize":6.5,"legend.frameon":False,"pdf.fonttype":42})
fg,ax=plt.subplots(1,2,figsize=(3.5,2.3),sharey=True); N=range(1,11)
def cur(x):
    o=[];b=10.
    for k in range(10):
        if k<len(x["steps"]): b=min(b,x["steps"][k]["objective"])
        o.append(b)
    return o
for a,d in zip(ax,("nmos","pmos")):
    for m,l,c in(("random","Random","#777"),("sobol","Sobol","#2a7f62"),("gpbo","Bayesian","#0b559f")):
        C=[cur(x) for x in L.G(m,d)]; a.plot(N,[st.median(z) for z in zip(*C)],"-",color=c,lw=1.2,label=l+" (median of 5)")
    for m,l,k in(("llm_rag","Qwen, retrieval (1 run)","o-"),("llm_norag","Qwen, no retrieval (1 run)","s--")):
        x=L.G(m,d)[0]; n=len(x["steps"]); a.plot(list(N)[:n],cur(x)[:n],k,color="#c8501e",ms=3,lw=1,mfc="#c8501e" if m=="llm_rag" else "w",label=l)
    a.axhline(1,color="k",ls=":",lw=.8); a.set_yscale("log"); a.set(xlabel="Simulations",title=d.upper(),ylim=(.2,12)); a.set_yticks([.3,1,3,10],["0.3","1","3","10"]); a.minorticks_off(); a.set_xticks([1,4,7,10])
ax[0].set_ylabel("Best error / limit so far"); h,l=ax[0].get_legend_handles_labels(); fg.legend(h,l,ncol=2,loc="lower center",columnspacing=1); fg.tight_layout(pad=.4,rect=(0,.2,1,1)); fg.savefig(L.B+"paper/figures/fig_loop.pdf")
