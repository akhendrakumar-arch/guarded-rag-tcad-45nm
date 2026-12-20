"""Full-coverage copy of the RAG database (production DB untouched): every passage gets a nomic-embed-text embedding; the 8 benchmark project notes are included."""
import sqlite3,shutil,json,urllib.request,array,math
P="/home/student/Documents/tcad/qwen_gpdk45_tcad_starter/knowledge_base/rag/sentaurus_rag_v2_benchmark.sqlite3"; D="/home/student/Documents/tcad/revision_R1/rag_full.sqlite3"
shutil.copy(P,D); db=sqlite3.connect(D); rows=db.execute("select id,title,content from chunks where id not in (select chunk_id from embeddings) order by id").fetchall(); print(len(rows),flush=True)
def emb(x):
    r=urllib.request.Request("http://127.0.0.1:11434/api/embed",data=json.dumps({"model":"nomic-embed-text:latest","input":x,"truncate":True}).encode(),headers={"Content-Type":"application/json"}); return json.loads(urllib.request.urlopen(r,timeout=900).read())["embeddings"]
for o in range(0,len(rows),32):
    b=rows[o:o+32]
    for (i,_,_),v in zip(b,emb([c for _,_,c in b])):
        a=array.array("f",v); db.execute("insert into embeddings values(?,?,?,?,?)",(i,"nomic-embed-text:latest",len(a),math.sqrt(sum(q*q for q in a)),a.tobytes()))
    db.commit()
    if o%320==0: print(o,flush=True)
print("DONE",db.execute("select count(*) from embeddings").fetchone())
