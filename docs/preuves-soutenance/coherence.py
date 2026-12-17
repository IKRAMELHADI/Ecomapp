"""Cross-check published evidence without rewriting any benchmark."""
from pathlib import Path
import csv, hashlib, json, statistics, subprocess

here=Path(__file__).resolve().parent
root=here.parents[1]
art=root/"artifacts/validation"
def load(name):
    return json.loads((art/(name+".json")).read_bytes())
def git(*args):
    return subprocess.check_output(["git",*args],cwd=root).decode().strip()
def digest(data):
    return hashlib.sha256(data).hexdigest()

if not __debug__: raise RuntimeError("Run without -O")
out={}
plan=load("postgres_performance")
assert plan["rows_before"]==plan["rows_after"]
for k in ["before","after"]:
    values=[x["Execution Time"] for x in plan[k]]
    assert len(values)==5 and statistics.median(values)==plan[k+"_median_ms"]
    out[k]=dict(ms=values,median=statistics.median(values),plans=sorted({x["Plan"]["Node Type"] for x in plan[k]}))
loadtest=load("postgres_load")
writes=0
out["pgbench"]=[]
for x in loadtest["scenarios"]:
    assert x["transactions_processed"]==x["log_samples"] and x["transactions_failed"]==0
    assert x["latency_p50_ms"]<=x["latency_p95_ms"]<=x["latency_p99_ms"]
    delta=x["transactions_processed"] if x["mode"]=="write" else 0
    assert x["rows_after"]-x["rows_before"]==delta==x["row_delta"]
    writes+=delta
    out["pgbench"].append({k:v for k,v in x.items() if k!="pgbench_output"})
assert loadtest["row_count"]+writes==loadtest["integrity_check"]["final_row_count"]
out["writes"]=writes
etl=load("etl_benchmark")
source=root/etl["source"]["path"]
out["olist_source"]=digest(source.read_bytes())==etl["source"]["sha256"] if source.exists() else None
for method,summary in etl["summary"].items():
    rows=[r for r in etl["runs"] if r["method"]==method]
    assert len(rows)==3 and all(r["integrity"]==etl["expected"] for r in rows)
    assert statistics.median(r["elapsed_sec"] for r in rows)==summary["median_sec"]
out["etl"]=etl["summary"]
for i in [1,2]:
    proof=json.loads((root/f"docs/preuves-finales/load{i}.json").read_bytes())
    assert all(not x["differences"] for x in proof["tables"].values())
    assert sum(proof["reconciled"].values())==proof["tables"]["orders"]["rows"]
    out[f"inserted{i}"]=sum(x["inserted"] for x in proof["tables"].values())
assert out["inserted2"]==0
for name in ("smartstock_benchmark","digital_twin_results"):
    d=load(name)
    raw=(art/(name+".csv")).read_bytes()
    rows=list(csv.DictReader(raw.decode().splitlines()))
    assert len(rows)==len(d["runs"])
    for a,b in zip(rows,d["runs"]):
        assert a.keys()==b.keys()
        for k,v in b.items():
            assert a[k]==("" if v is None else v) if isinstance(v,str) or v is None else float(a[k])==v
    out[name]=dict(rows=len(rows))
    if name.startswith("smart"):
        out[name]["digest"]=d["csv_sha256"]==digest(raw)
        out[name]["digest_crlf"]=d["csv_sha256"]==digest(raw.replace(b"\r\n",b"\n").replace(b"\n",b"\r\n"))
        for g in d["summary"]:
            sub=[x for x in d["runs"] if all(x[k]==g[k] for k in ("scenario","strategy","n"))]
            assert {x["seed"] for x in sub}==set(range(10))
            for k in sub[0].keys()-{"scenario","strategy","seed","n"}:
                assert abs(statistics.mean(x[k] for x in sub)-g[k])<1e-5
        assert all(r["accepted"]+r["rejected"]==r["n"] for r in d["runs"])
        out[name].update(decisions=sum(r["n"] for r in d["runs"]),oversold=sum(r["oversold"] for r in d["runs"]))
    else:
        for size,median in d["median_batch_ms"].items():
            group=[x for x in d["runs"] if x["requests"]==int(size)]
            assert len(group)==9 and statistics.median(x["batch_ms"] for x in group)==median
            for seed in d["seeds"]:
                assert len({x["sequence"] for x in group if x["seed"]==seed})==1
        assert all(r["filled"]+r["refused"]==r["requests"] and r["served"]+r["missing"]==r["wanted"] for r in d["runs"])
        out[name]["medians"]=d["median_batch_ms"]
refs=["7952227","b738d33","4787a90","6177892"]
out["refs"]={r:git("rev-parse",r) for r in refs}
out["overlaps"]={}
for a,b in [(0,1),(0,2),(1,2),(0,3)]:
    x,y=refs[a],refs[b]
    base=git("merge-base",x,y)
    shared=set(git("diff","--name-only",base,x).splitlines())&set(git("diff","--name-only",base,y).splitlines())
    out["overlaps"][x+"..."+y]=dict(base=base,unique=git("rev-list","--left-right","--count",x+"..."+y),
        paths={p:git("rev-parse",x+":"+p)==git("rev-parse",y+":"+p) for p in sorted(shared)})
for ref in refs[:3:2]:
    seed=json.loads(git("show",ref+":data/seed/aquasave_catalog.json"))
    out[ref]=dict(products=len(seed["products"]),inventory=len(seed["inventory"]))
(here/"coherence.json").write_text(json.dumps(out,indent=2)+"\n")
print("Coherence OK",out["olist_source"],out["smartstock_benchmark"],out["overlaps"],out[refs[0]],out[refs[2]])
