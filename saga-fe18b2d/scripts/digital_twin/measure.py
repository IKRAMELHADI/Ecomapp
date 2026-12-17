"""Paired timings for synthetic snapshots. Compilation excluded, JVM launch included."""
import csv
import json
from time import perf_counter
from pathlib import Path
import statistics
import api
import advisor
import simulation as sim

OUT=sim.ROOT/"docs/preuves/validation"
if __name__=="__main__":
    sim.java_args()
    state=api.capture("synthetic","",False)
    rows=[]
    for days,daily in [(1,10),(10,15),(30,100)]:
        for seed in (42,43,44):
            q=sim.Scenario(snapshot="0"*32,products=list(state["products"]),closed=[2],change=100,
                           horizon=days,daily=daily,start=min(3,days),seed=seed)
            start=perf_counter()
            trio=sim.run(state,q,[(name,[]) for name in sim.TYPES])
            ms=round(1000*(perf_counter()-start),2)
            assert len({r["sequence"] for r in trio})==1
            for r in trio:
                end=r["days"][-1]
                row=dict(seed=seed,horizon=days,strategy=r["strategy"],sequence=r["sequence"],batch_ms=ms)
                row.update({k:v for k,v in end.items() if k not in ("nodes","today","day")})
                rows.append(row)
    medians={n:statistics.median(r["batch_ms"] for r in rows if r["requests"]==n and r["strategy"]=="FIRST_FIT")
             for n in (20,300,6000)}
    proof=dict(synthetic=True,seeds=[42,43,44],median_batch_ms=medians,runs=rows)
    with (OUT/"digital_twin_results.csv").open("w",encoding="utf8",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (OUT/"digital_twin_results.json").write_text(json.dumps(proof,indent=2)+"\n")
    for filename,schema in [("openapi",api.app.openapi()),("advice",advisor.Advice.model_json_schema())]:
        (Path(__file__).parent/(filename+".json")).write_text(json.dumps(schema,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    print(medians,"paired runs",len(rows))
