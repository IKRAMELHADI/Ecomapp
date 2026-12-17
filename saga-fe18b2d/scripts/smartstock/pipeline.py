"""Fresh local recipe. No host ports, no reuse of existing project names."""
from pathlib import Path
import os
import json
import secrets
import subprocess
import sys
import tempfile
import time

here = Path(__file__).resolve().parents[1]/"bc1"
os.chdir(here.parents[1])
if not __debug__ or os.getenv("PYTHONOPTIMIZE"):
    raise SystemExit("Assertions required")
name = "bc" + secrets.token_hex(8)
work = Path(tempfile.gettempdir()) / name
work.mkdir(mode=0o700)
print("Private work directory", work, flush=True)
dc = ["docker", "compose", "-p", name, "-f", work/"compose.json"]


def run(*args, stdin=None, output=None):
    if output:
        with (work/output).open("wb") as stream:
            subprocess.run(args, check=True, stdout=stream, input=stdin)
    else:
        subprocess.run(args, check=True, input=stdin)


def script(file, **kwargs):
    run(sys.executable, here/file, work, **kwargs)


def build(tag, context, dockerfile):
    run("docker", "build", "-t", name+tag, "-f", "-", context, stdin=dockerfile.encode())


try:
    script("prepare.py")
    script("complete.py")
    cfg=json.loads((work/"compose.json").read_text())
    assert cfg["name"]==name and not any(v.get("ports") for v in cfg["services"].values())
    assert not any(v.get("external") or not v["name"].startswith(name+"_")
                   for group in ("networks","volumes") for v in cfg.get(group,{}).values())
    def compose(*args):
        run(*dc,*args,output="compose.log")
    compose("up","-d","--wait","kafka","minio")
    for job in ("kafka-init","minio-init"):
        compose("run","--rm","--no-deps",job)
    # Optional existing Spark/Delta runtime. Always overlay the fetched source.
    base=os.getenv("SS_DATA_BASE")
    if base:
        build("-data",work/"data-root/data",f"FROM {base}\nWORKDIR /app\nCOPY . .\n")
    else:
        compose("build","stage-events")
    compose("build","dashboard-api")
    inventory=Path("services/stock-service")
    jar,=(inventory/"target").glob("inventory-*-app.jar")
    assert jar.stat().st_mtime >= max(p.stat().st_mtime for p in (inventory/"src/main").rglob("*") if p.is_file())
    runtime="FROM eclipse-temurin:21-jre-alpine"
    dockerfile=runtime+(inventory/"Dockerfile").read_text(encoding="utf8").split(runtime,1)[1]
    build("-inventory",jar.parent,dockerfile.replace("--from=builder /app/target/",""))
    for service, folder in (("orders", "orders-service"), ("payments", "payment-service")):
        folder = Path("services")/folder
        run("docker", "build", "-t", name+"-"+service, folder)
        run("docker", "build", "-t", name+"-"+service+"-relay", "-f", folder/"Dockerfile.relay", folder)
    build("-ik", work/"ik", """FROM python:3.14-slim
WORKDIR /app
COPY services/catalog/requirements.txt services/catalog/requirements.txt
COPY services/gateway/requirements.txt services/gateway/requirements.txt
RUN pip install --no-cache-dir -r services/gateway/requirements.txt
COPY services services
USER 10001
""")
    compose("up","-d","--wait","--wait-timeout","200","postgres","mongodb","inventory","payments",
            "orders","catalog","gateway","inventory-relay","orders-relay","payments-relay",
            "spark-orders","dashboard-api","ingest-raw","spark-alerts","stage-events")
    sys.path.insert(0,str(here))
    sys.argv=[sys.argv[0],str(work)]
    import check
    sql,api,dc_call=check.sql,check.api,check.dc
    sql("""INSERT INTO orders.customers(id,name,email) VALUES (1,'test','test@example.invalid');
    INSERT INTO inventory.warehouses(id,name,capacity_units) VALUES (1,'test',1000);
    INSERT INTO inventory.stock VALUES (101,1,20,0),(102,1,0,0);""")
    check.run("catalog",'''from services.catalog.storage import connect,products_collection
products_collection(connect()).insert_one(dict(product_id=101,name="Test",category="Test",description="Test",
    price_cents=750,active=True,attributes={}))
print("catalog ready")''')
    api('''
body=dict(customer_id=1,product_id=101,quantity=12,unit_price_cents=750,currency="EUR")
a=req(orders+"/v1/orders",201,admin,body,"smart")
assert a["stage"]=="confirmed" and a["allocation_strategy"]=="SMARTSTOCK"
assert req(orders+"/v1/orders",200,admin,body,"smart")==a
assert order("explicit",4,201)["stage"]=="confirmed"
''')
    check.drain()
    ids=sql(" UNION ALL ".join("SELECT event_id FROM "+s+".outbox WHERE published" for s in ["inventory","payments","orders"])+";").splitlines()
    messages=json.loads(dc_call("exec","-T","spark-orders","python","-",code='''
import json,time
from events import event_errors,TOPICS
from confluent_kafka import Consumer,TopicPartition
topics=['orders.events','payments.events','inventory.events','logistics.events']
c=Consumer({'bootstrap.servers':'kafka:9092','group.id':'audit','enable.auto.commit':False})
ps=[TopicPartition(t,p,0) for t in topics for p in range(3)]
n=sum(c.get_watermark_offsets(p,timeout=10)[1] for p in ps)
c.assign(ps)
rows=[]
for _ in range(n):
 m=c.poll(12)
 assert m is not None and not m.error()
 e=json.loads(m.value())
 assert not event_errors(m.value()) and m.topic()==TOPICS[e['event_type']]
 p=e['payload']
 k={'orders.events':'order_id','payments.events':'payment_id','logistics.events':'warehouse_id'}.get(m.topic())
 assert m.key().decode()==(str(p[k]) if k else f"{p['product_id']}-{p['warehouse_id']}")
 rows.append([m.topic(),m.partition(),m.offset(),m.key().decode(),e])
c.close()
print(json.dumps(rows))
'''))
    assert len(messages)==len(ids)==12 and {e["event_id"] for *_,e in messages}==set(ids)
    traces=[]
    for order in [1,2]:
        events=[e for *_,e in messages if e["payload"].get("order_id")==order]
        assert len({e["correlation_id"] for e in events})==1
        created=next(e["payload"] for e in events if e["event_type"]=="order_created")
        paid=next(e["payload"] for e in events if e["event_type"]=="order_confirmed")
        assert created["items"][0]["warehouse_id"]==(None if order==1 else 1)
        if order==1:
            assert paid["allocated_warehouse_id"]==1 and paid["allocation_strategy"]=="SMARTSTOCK"
        else:
            assert "allocation_strategy" not in paid and "allocated_warehouse_id" not in paid
        traces.append(dict(order=order,correlation=events[0]["correlation_id"],created=created["items"][0]["warehouse_id"],
                           strategy=paid.get("allocation_strategy"),allocated=paid.get("allocated_warehouse_id")))
    messages.sort()
    for attempt in range(25):
        time.sleep(8)
        try:
            lake=json.loads(dc_call("exec","-T","stage-events","python","-",code='''
from deltalake import DeltaTable
import os,json
opts=dict(AWS_ENDPOINT_URL='http://minio:9000',AWS_ACCESS_KEY_ID=os.environ['MINIO_ACCESS_KEY'],AWS_SECRET_ACCESS_KEY=os.environ['MINIO_SECRET_KEY'],AWS_REGION='us-east-1',AWS_ALLOW_HTTP='true')
out={}
for path in ['raw/kafka_events','staging/events','staging/quarantine_events']:
 table=DeltaTable('s3://'+path,storage_options=opts)
 if path=='staging/events':
  payloads=[json.loads(r['payload']) for r in table.to_pyarrow_table(columns=['payload']).to_pylist()]
  out['smart']=[p.get('allocated_warehouse_id') for p in payloads if p.get('allocation_strategy')=='SMARTSTOCK']
 rows=table.to_pyarrow_table(columns=['topic','partition','offset']).to_pylist()
 out[path]=sorted([[r['topic'],r['partition'],r['offset']] for r in rows])
print(json.dumps(out),flush=True)
os._exit(0)
'''))
            dashboard=json.loads(dc_call("exec","-T","dashboard-api","python","-",code='''
import os,jwt,time,urllib.request,json
now=int(time.time())
token=jwt.encode(dict(sub="validation",roles=["analyst"],iss="aquasave-auth",aud="aquasave-api",iat=now,exp=now+100),os.environ['AQUASAVE_JWT_SECRET'],algorithm='HS256')
out={}
for path in ['summary','alerts','warehouses']:
 req=urllib.request.Request('http://localhost:8000/v1/dashboard/'+path,headers={'Authorization':'Bearer '+token})
 with urllib.request.urlopen(req,timeout=12) as res:
  out[path]=json.load(res)
print(json.dumps(out))
'''))
            summary=dashboard["summary"]
            print(len(lake["raw/kafka_events"]),len(lake["staging/events"]),len(lake["staging/quarantine_events"]),summary["orders"],summary["revenue_cents"],summary["stockout_rate_pct"],flush=True)
            assert lake["raw/kafka_events"]==lake["staging/events"]==[r[:3] for r in messages]
            assert not lake["staging/quarantine_events"] and lake["smart"]==[1]
            assert (summary["orders"],summary["revenue_cents"],summary["stockout_rate_pct"])==(2,12000,50.0)
            assert summary["sources"]["stock"]["status"]=="ok"
            assert any(w["warehouse_id"]==1 and w["stock_quantity"]==4 for w in dashboard["warehouses"]["warehouses"])
            break
        except (AssertionError,subprocess.CalledProcessError,KeyError):
            if attempt==24: raise
    proof=dict(data_ref=subprocess.check_output(["git","rev-parse","origin/feat/data-platform"]).decode().strip(),
               published=len(ids),broker=len(messages),raw=len(lake["raw/kafka_events"]),staged=len(lake["staging/events"]),
               quarantined=0,staged_allocated_sites=lake["smart"],orders=traces,
               dashboard={k:summary[k] for k in ("orders","revenue_cents","stockout_rate_pct")},
               records=[dict(topic=t,partition=p,offset=o,key=k,event=e["event_type"],id=e["event_id"],correlation=e["correlation_id"]) for t,p,o,k,e in messages])
    Path("docs/preuves/validation/smartstock_pipeline.json").write_text(json.dumps(proof,indent=2)+"\n")
    print("Pipeline passed",flush=True)
finally:
    if (work/"compose.json").exists():
        run(*dc, "--profile", "*", "down", "-v", "-t", "5")
        (work/"compose.json").unlink()
    private = work/"private"
    if private.is_dir():
        for file in private.iterdir():
            file.unlink()
        private.rmdir()
