"""Verify broker records, Delta snapshots and dashboard values after check.py."""
from check import dc,work
import json

messages=json.loads(dc("exec","-T","spark-orders","python","-",code='''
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
ids=json.loads((work/"published.json").read_text())
assert len(messages)==len(ids)==23 and {e["event_id"] for *_,e in messages}==set(ids)
messages.sort()
for order in [1,2,3,4]:
    events=[e for *_,e in messages if e["payload"].get("order_id")==order]
    assert len({e['correlation_id'] for e in events})==1
    if order==4:
        assert sorted(e["event_type"] for e in events)==["order_created","order_failed"]
        continue
    assert {e["event_type"] for e in events}=={"order_created","stock_reserved",*(
        ["order_failed","payment_failed","stock_released"] if order==2 else
        ["order_confirmed","payment_succeeded","stock_confirmed"])}
    assert next(e for e in events if e["event_type"]=="order_created")["payload"]["items"][0]["warehouse_id"]==1
assert [e["payload"]["available_quantity"] for t,_,_,_,e in messages if t=="inventory.events"]==[15,15,30,3,30,25,25,4]
assert [e["payload"]["stock_quantity"] for t,_,_,_,e in messages if t=="logistics.events"]==[15,30,25,4]
lake=json.loads(dc("exec","-T","stage-events","python","-",code='''
from deltalake import DeltaTable
import os,json
opts=dict(AWS_ENDPOINT_URL='http://minio:9000',AWS_ACCESS_KEY_ID=os.environ['MINIO_ACCESS_KEY'],AWS_SECRET_ACCESS_KEY=os.environ['MINIO_SECRET_KEY'],AWS_REGION='us-east-1',AWS_ALLOW_HTTP='true')
out={}
for path in ['raw/kafka_events','staging/events','staging/quarantine_events']:
 table=DeltaTable('s3://'+path,storage_options=opts)
 rows=table.to_pyarrow_table(columns=['topic','partition','offset']).to_pylist()
 out[path]=sorted([[r['topic'],r['partition'],r['offset']] for r in rows])
print(json.dumps(out),flush=True)
os._exit(0)
'''))
print({k:len(v) for k,v in lake.items()})
assert lake["raw/kafka_events"]==lake["staging/events"]==[r[:3] for r in messages]
assert not lake["staging/quarantine_events"]
dashboard=json.loads(dc("exec","-T","dashboard-api","python","-",code='''
import os,jwt,time,urllib.request,json
now=int(time.time())
token=jwt.encode(dict(sub="validation",roles=["analyst"],iss="aquasave-gateway",aud="aquasave-api",iat=now,exp=now+100),os.environ['AQUASAVE_JWT_SECRET'],algorithm='HS256')
out={}
for path in ['summary','alerts','warehouses']:
 req=urllib.request.Request('http://localhost:8000/v1/dashboard/'+path,headers={'Authorization':'Bearer '+token})
 with urllib.request.urlopen(req,timeout=12) as res:
  out[path]=json.load(res)
print(json.dumps(out))
'''))
assert any(w["warehouse_id"]==1 and w["stock_quantity"]==4 for w in dashboard["warehouses"]["warehouses"])
summary=dashboard["summary"]
print(summary['orders'],summary['revenue_cents'],summary["stockout_rate_pct"],summary["sources"]["stock"])
assert (summary["orders"],summary["revenue_cents"],summary["stockout_rate_pct"])==(2,7500,50.0)
assert summary["sources"]["stock"]["status"]=="ok"
assert any(a["type"]=="rupture_proche" and a["value"]<=4 for a in dashboard["alerts"]["alerts"])
metrics=json.loads(dc("exec","-T","gateway","python","-",code='''
import httpx,json
out={}
for metric in ("aquasave_outbox_events","aquasave_service_ready","up"):
    r=httpx.get("http://prometheus:9090/api/v1/query",params={"query":metric})
    r.raise_for_status()
    out[metric]=r.json()["data"]["result"]
print(json.dumps(out))
'''))
for name in ("up","aquasave_service_ready"):
    assert {v["metric"]["job"]:float(v["value"][1]) for v in metrics[name]}==dict.fromkeys(("inventory","payments","orders"),1)
for job,expected in {"inventory":12,"orders":8,"payments":3}.items():
    states={v["metric"]["state"]:float(v["value"][1]) for v in metrics["aquasave_outbox_events"]
            if v["metric"]["job"]==job}
    assert states["published"]==expected and states["pending"]==states["errors"]==0, states
(work/"proof.json").write_text(json.dumps(dict(messages=messages,lake=lake,dashboard=dashboard,prometheus=metrics),indent=2))
print("Verified 23 messages, all offsets in raw and staging, no quarantine, stock alert and KPI")
