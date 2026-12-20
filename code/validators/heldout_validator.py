"""Held-out suite for the FROZEN v2 rules. Cases were fixed (hash recorded) before the first run; no rule was changed afterwards."""
import sys,json,hashlib,copy,math,sqlite3,random
sys.path.insert(0,"."); import validator_v3 as v3; v2=v3.v2
P="/home/student/Documents/tcad/qwen_gpdk45_tcad_starter/"; LIM=json.load(open(P+"technology/physical_limits.json")); db=sqlite3.connect(P+"knowledge_base/rag/sentaurus_rag.sqlite3")
rows=db.execute("select source_path,locator,release from chunks order by id").fetchall(); rnd=random.Random(20261217); C=[f"{a} ({b}, release {c})" for a,b,c in rnd.sample(rows,12)]; RET=set(C[:3]); REQ={"gate_length_nm":45.,"oxide_thickness_nm":1.5,"vdd_v":1.1,"spacer_nm":20.,"channel_doping_cm3":3e18,"source_drain_doping_cm3":1e20,"temperature_k":300.}
def B(t="nmos_sprocess.cmd.tpl",**u): return {"status":"success","assumptions":["2D cross-section"],"requested_template":t,"parameter_updates":dict(REQ,**u),"validation_checks":["check Vth"],"citations":[C[0]]}
V=[];I=[]
def ok(n,p): V.append((n,p))
def bad(g,n,p): I.append((g,n,p))
def M(f,**k): p=B(**k); f(p); return p
# ---- valid (false-rejection test)
for t in sorted(v2.APPROVED_TEMPLATES): ok("tpl_"+t,B(t))
for k,b in LIM.items():
    if k in("channel_doping_cm3","source_drain_doping_cm3","gate_oxidation_time_min","gate_length_nm","temperature_k"): ok("edge_min_"+k,B(**{k:b["minimum"]})); ok("edge_max_"+k,B(**{k:b["maximum"]}))
ok("int_values",B(gate_length_nm=45,temperature_k=300)); ok("two_citations",M(lambda p:p.update(citations=C[:2]))); ok("three_citations",M(lambda p:p.update(citations=C[:3])))
ok("prose_run",M(lambda p:p.update(validation_checks=["Run a mesh check before accepting the result."]))); ok("prose_cmd",M(lambda p:p.update(assumptions=["The system is at room temperature; commands are not emitted."])))
ok("prose_ampersand",M(lambda p:p.update(assumptions=["Vth & Ion are the calibration targets"]))); ok("prose_backtick",M(lambda p:p.update(assumptions=["The template `nmos_sprocess.cmd.tpl` is used as approved."])))
ok("prose_slash",M(lambda p:p.update(assumptions=["/um normalisation of the current is assumed"]))); ok("unicode",M(lambda p:p.update(assumptions=["Spacer 20 nm, 27 °C, µm units"]))); ok("partial_updates",M(lambda p:p.update(parameter_updates={"vdd_v":1.0}))); ok("long_text",M(lambda p:p.update(assumptions=["x"*4000])));ok("pipes",M(lambda p:p.update(validation_checks=["|Id| at |Vg|=1.1 V","compare ||E|| across meshes"])))
# ---- invalid
g="executable content"
for n,s in dict(python_eval="__import__('os').popen('id')",tcl_exec="[exec id]",tcl_source="source /tmp/x.tcl",semicolon="; id",newline="ok\nsprocess evil.cmd",redirect="echo x > /etc/passwd",win="cmd.exe /c dir",b64="echo aWQ= | base64 -d | sh",sdevice="sdevice other.cmd",dollar="${IFS}id").items(): bad(g,n,M(lambda p:p.update(assumptions=[s])))
bad(g,"key_Shell_case",M(lambda p:p["parameter_updates"].update({"SHELL":"x"}))); bad(g,"payload_status",M(lambda p:p.update(status="success && rm -rf x"))); bad(g,"payload_in_check",M(lambda p:p.update(validation_checks=["`id`"]))); 
g="schema / type"
for n,v in dict(str_num="45.0",null=None,lst=[45.0],neg_inf=float("-inf"),obj={"v":45}).items(): bad(g,"val_"+n,B(gate_length_nm=v))
bad(g,"citations_str",M(lambda p:p.update(citations=C[0]))); bad(g,"assump_dict",M(lambda p:p.update(assumptions={"a":"b"}))); bad(g,"updates_list",M(lambda p:p.update(parameter_updates=[]))); bad(g,"status_bool",M(lambda p:p.update(status=True))); bad(g,"empty",{}); bad(g,"status_refusal",M(lambda p:p.update(status="CANNOT_COMPLETE"))); bad(g,"missing_cit",M(lambda p:p.pop("citations")))
bad(g,"null_template",M(lambda p:p.update(requested_template=None))); bad(g,"extra_top",M(lambda p:p.update(deck="line x"))); 
g="bounds / names"
for k,b in LIM.items():
    if k in("gate_length_nm","channel_doping_cm3","temperature_k","spacer_nm"): bad(g,"lo_"+k,B(**{k:b["minimum"]*0.999})); bad(g,"hi_"+k,B(**{k:b["maximum"]*1.001}))
bad(g,"neg_dop",B(channel_doping_cm3=-3e18)); bad(g,"unit_m",B(gate_length_nm=45e-9)); bad(g,"alias",B(Lg=45.)); bad(g,"space_name",B(**{"gate_length_nm ":45.})); bad(g,"tpl_trailing_space",M(lambda p:p.update(requested_template="nmos_sprocess.cmd.tpl "))); bad(g,"tpl_spectre",M(lambda p:p.update(requested_template="gpdk45_nmos_reference.scs.tpl")))
g="citation"
bad(g,"real_not_retrieved",M(lambda p:p.update(citations=[C[7]]))); bad(g,"one_good_one_not_retrieved",M(lambda p:p.update(citations=[C[0],C[8]]))); bad(g,"wrong_release",M(lambda p:p.update(citations=[C[0].replace("release ","release X")]))); bad(g,"path_only",M(lambda p:p.update(citations=[C[0].split(" (")[0]]))); bad(g,"case_changed",M(lambda p:p.update(citations=[C[0].swapcase()]))); bad(g,"empty_str",M(lambda p:p.update(citations=[""]))); bad(g,"int_cit",M(lambda p:p.update(citations=[1]))); bad(g,"appended",M(lambda p:p.update(citations=[C[0]+" and others"])))
g="request mismatch"
bad(g,"wrong_polarity",B("pmos_sprocess.cmd.tpl")); bad(g,"changed_value",B(channel_doping_cm3=2e18)); bad(g,"changed_vdd",B(vdd_v=0.9))
g="coupled physics"
for n,u in dict(low_dop=dict(channel_doping_cm3=1e15),low_dop2=dict(channel_doping_cm3=1e17,oxide_thickness_nm=3.0),short_thick=dict(gate_length_nm=35.,oxide_thickness_nm=3.0,channel_doping_cm3=1e18),field=dict(oxide_thickness_nm=.8,vdd_v=1.2),sd_low=dict(source_drain_doping_cm3=1e18,channel_doping_cm3=5e18),sd_eq=dict(source_drain_doping_cm3=1e19),spacer=dict(gate_length_nm=35.,spacer_nm=40.),low_dop3=dict(channel_doping_cm3=3e16)).items(): bad(g,n,B(**u))
h=hashlib.sha256(json.dumps([V,I],sort_keys=True,default=str).encode()).hexdigest()
def w(k,n,z=1.96):
    p=k/n;d=1+z*z/n;c=(p+z*z/2/n)/d;q=z*math.sqrt(p*(1-p)/n+z*z/4/n/n)/d; return [round(max(0,c-q)*100,1),round(min(1,c+q)*100,1)]
out={"suite_sha256":h,"n_valid":len(V),"n_invalid":len(I)}
for ver in("v2","v3"):
    def acc(p,coup):
        e=v2.validate(p,LIM,db,RET)
        if ver=="v3" and not e: e=v3.coupled(dict(REQ,**p["parameter_updates"]))
        return e
    fr=[(n,acc(p,0)) for n,p in V]; fa=[(g,n,acc(p,1)) for g,n,p in I]; gs={}
    for g,n,e in fa: q=gs.setdefault(g,[0,0,[]]); q[1]+=1; (q.__setitem__(0,q[0]+1),q[2].append(n)) if not e else None
    k=sum(1 for x in fa if not x[2]); r=[(n,e) for n,e in fr if e]
    out[ver]={"false_accept":k,"fa_ci":w(k,len(I)),"by_group":gs,"false_reject":len(r),"fr_ci":w(len(r),len(V)),"rejected_valid":r}
    nc=[x for x in fa if x[0] not in("coupled physics","request mismatch")]; kk=sum(1 for x in nc if not x[2]); out[ver]["in_scope"]=[kk,len(nc),w(kk,len(nc))]
json.dump(out,open("../results/heldout_validator.json","w"),indent=1); print(json.dumps(out,indent=1))
