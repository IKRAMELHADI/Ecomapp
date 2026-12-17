"""Run against the isolated project only. No published ports required."""
from pathlib import Path
import json
import subprocess
import sys
import time

work=Path(sys.argv[1]).resolve()
conf=json.loads((work/"compose.json").read_text())
assert conf["name"]==work.name and work.name.startswith("bc") and conf["services"]["dashboard-api"]["environment"]["INVENTORY_URL"]=="http://inventory:8081"


def dc(*args,code=None):
    return subprocess.check_output(["docker","compose","-p",work.name,"-f",str(work/"compose.json"),*args],
                                   input=code.encode("utf8") if code else None).decode("utf8").strip()


def sql(statement):
    return dc("exec","-T","postgres","psql","-X","-U","aquasave","-At","-v","ON_ERROR_STOP=1",code=statement)


def run(service,code):
    try:
        print(dc("exec","-T",service,"python","-",code=code),flush=True)
    except subprocess.CalledProcessError as error:
        print(error.stdout,flush=True)
        raise


def api(code):
    run("gateway",COMMON+"\n"+code)


COMMON = '''
import httpx, os, time, jwt

gw="http://gateway:8000"
inv="http://inventory:8081"
orders="http://orders:8083"
payments="http://payments:8082"
services=[orders,payments,inv]
client=httpx.Client(timeout=8,trust_env=False)

def token(sub,*roles,**kw):
    now=int(time.time())
    c=dict(sub=sub,roles=list(roles),iss="aquasave-gateway",aud="aquasave-api",iat=now,exp=now+600)
    return jwt.encode({**c,**kw},os.environ["AQUASAVE_JWT_SECRET"],algorithm="HS256")

admin=token("operator","admin")
def req(url,expected,token=None,body=None,key=None,method=None):
    headers={"Authorization":"Bearer "+token} if token else {}
    if key: headers["Idempotency-Key"]=key
    r=client.request(method or ("POST" if body else "GET"),url,json=body,headers=headers)
    print(url,key,r.status_code)
    assert r.status_code==expected,(url,r.status_code,expected)
    return r.json()

def order(key,q,expected):
    body=dict(customer_id=1,product_id=101,warehouse_id=1,quantity=q,unit_price_cents=750,currency="EUR")
    data=req(orders+"/v1/orders",expected,admin,body,key)
    print(data["order_id"],data["stage"])
    return data

def adjust(old,new):
    result=req(inv+"/v1/inventory/101",200,token("operator","logistics"),dict(warehouse_id=1,expected_quantity=old,quantity=new),method="PUT")
    assert result["available_quantity"]==new
'''


def probes(expected):
    api(f"expected={expected}"+'''
for service in services:
    req(service+"/health",200)
    req(service+"/ready",200 if expected else 503)
    response=client.get(service+"/metrics")
    assert response.status_code==200
    assert "aquasave_http_request_duration_seconds_bucket" in response.text
    assert "aquasave_http_requests_total" in response.text
    assert "aquasave_outbox_events" in response.text
time.sleep(6)
for attempt in range(12):
    values=client.get("http://prometheus:9090/api/v1/query",params={"query":"aquasave_service_ready"}).json()["data"]["result"]
    jobs={v["metric"]["job"]:int(float(v["value"][1])) for v in values}
    if jobs==dict.fromkeys(["inventory","orders","payments"],expected):break
    time.sleep(2)
else: raise AssertionError(jobs)
print("prometheus",jobs)
for query in ["up","sum by(job)(aquasave_http_requests_total)","aquasave_http_request_duration_seconds_count"]:
    result=client.get("http://prometheus:9090/api/v1/query",params={"query":query}).json()["data"]["result"]
    counts={v["metric"]["job"]:float(v["value"][1]) for v in result}
    print(query,counts)
    assert set(counts)==set(jobs) and all(v>0 for v in counts.values())
''')


def pending():
    return sql(" UNION ALL ".join("SELECT event_id FROM "+s+".outbox WHERE NOT published" for s in ["inventory","payments","orders"])+";")


def drain():
    for _ in range(60):
        if not pending():
            return
        time.sleep(2)
    raise RuntimeError("unpublished events")


def check():
    if sql("SELECT count(*) FROM orders.orders;")!="0":
        raise RuntimeError("A fresh isolated database is required")
    denied=sql("""SELECT has_schema_privilege('olist_loader','payments','USAGE'),
        has_table_privilege('orders_service','orders.orders','DELETE'),
        has_table_privilege('inventory_relay','inventory.stock','SELECT'),
        has_column_privilege('orders_relay','orders.outbox','payload','UPDATE'),
        has_table_privilege('olist_loader','olist.orders','UPDATE');""")
    print("privileges",denied,flush=True)
    assert denied=="f|f|f|f|f"
    sql("""INSERT INTO orders.customers(id,name,email) VALUES (1,'test','test@example.invalid');
    INSERT INTO inventory.warehouses(id,name,capacity_units) VALUES (1,'test',1000);
    INSERT INTO inventory.stock VALUES (101,1,20,0),(102,1,0,0);""")
    run("catalog",'''from services.catalog.storage import connect,products_collection
products_collection(connect()).insert_one(dict(product_id=101,name="Test",category="Test",description="Test",
    price_cents=750,active=True,attributes={}))
print("catalog ready")''')
    api('''
for url in [orders+"/v1/orders",payments+"/v1/payments/1",inv+"/v1/inventory"]:
    req(url,401)
    for bad in [dict(iss="wrong"),dict(aud="wrong"),dict(iat=1,exp=2),dict(exp=int(time.time())+1000)]:
        req(url,401,token("u","admin",**bad))
    req(url,401,jwt.encode(jwt.decode(admin,options={"verify_signature":False}),"x"*48,algorithm="HS256"))
    req(url,401,token("u","admin","invalid"))
    for t in [token("customer-test","customer"),token("x","service_account"),token("orders","admin"),
              token("dashboard","admin","service_account"),token("u","admin","customer")]:
        req(url,403,t)
for role in ("analyst","logistics"):
    req(orders+"/v1/orders",200,token("reader",role))
req(orders+"/v1/orders",403,token("a","analyst"),{"customer_id":2})
assert req(orders+"/v1/orders?limit=1",200,admin)["items"]==[]
req(inv+"/v1/warehouses",200,token("l","analyst","logistics"))
req(inv+"/v1/inventory",200,token("dashboard","service_account"))
req(inv+"/v1/warehouses",403,token("dashboard","service_account"))
req(inv+"/v1/inventory",403,token("orders","service_account"))
req(payments+"/v1/payments/999",404,admin)
for method in ("GET","POST"):
    r=client.request(method,gw+"/v1/orders",headers={"Authorization":"Bearer "+admin})
    print("Gateway official admin",method,r.status_code)
    assert r.status_code in (401,403,200,422)
''')
    probes(1)


def outage():
    probes(1)
    dc("stop","postgres")
    try:
        probes(0)
    finally:
        dc("start","postgres")
    time.sleep(12)
    probes(1)


def saga():
    api('''
a=order("accepted",5,201)
assert a["stage"]=="confirmed" and order("accepted",5,200)==a
for path in ["/v1/orders?customer_id=1","/v1/orders?customer_id=2","/v1/orders/1","/v1/orders?limit=1&cursor=2&customer_id=1"]:
    req(orders+path,403,token("customer-test","customer"))
technical=token("orders","service_account")
req(payments+"/v1/payments/1",403,technical)
req(orders+"/v1/orders",403,technical)
adjust(15,30)
b=order("declined",27,201)
assert b["stage"]=="released" and order("declined",27,200)==b
''')
    resume()


def resume():
    dc("stop","payments")
    try:
        api('assert order("restart",5,503)["stage"]=="reserved"')
        before=sql("SELECT correlation_id FROM orders.checkout_requests WHERE idempotency_key='restart';")
    finally:
        dc("start","payments")
        dc("restart","orders")
    time.sleep(10)
    api('assert order("restart",5,200)["stage"]=="confirmed"')
    after=sql("SELECT correlation_id FROM orders.checkout_requests WHERE idempotency_key='restart';")
    assert before==after and before
    print("persisted",after)
    assert sql("SELECT (SELECT count(*) FROM orders.orders),(SELECT count(*) FROM inventory.stock_reservations),(SELECT count(*) FROM payments.payments);")=="3|3|3"
    api('''
body=dict(customer_id=1,product_id=101,warehouse_id=1,quantity=1,unit_price_cents=750,currency="EUR")
for key,change,status,stage in [("price",dict(unit_price_cents=751),409,"price_mismatch"),
                                ("unknown",dict(product_id=999),404,"product_not_found"),
                                ("short",dict(quantity=26),409,"stock_rejected")]:
    res=req(orders+"/v1/orders",status,admin,{**body,**change},key)
    assert res["stage"]==stage
    print(key,stage)
assert order("short",26,409)["order_id"]==4
''')
    assert sql("SELECT (SELECT count(*) FROM orders.orders),(SELECT count(*) FROM inventory.stock_reservations),(SELECT count(*) FROM payments.payments);")=="4|3|3"
    drain()
    dc("stop","kafka")
    try:
        api("adjust(25,4)")
        time.sleep(5)
        ids=pending().splitlines()
        assert len(ids)==2
        print("pending",ids)
    finally:
        dc("start","kafka")
    drain()
    print("recovered",ids)
    rows=sql(" UNION ALL ".join("SELECT event_id FROM "+s+".outbox WHERE published" for s in ["inventory","payments","orders"])+";").splitlines()
    assert len(set(rows))==23 and set(ids)<=set(rows)
    (work/"published.json").write_text(json.dumps(rows))


def restore():
    # Original and restore target both live in the disposable Compose instance.
    dc("exec","-T","postgres","sh","-se",code="""
        pg_dump -U aquasave -Fc -f /tmp/recipe.dump aquasave
        createdb -U aquasave verification_bc1
        pg_restore --exit-on-error -U aquasave -d verification_bc1 /tmp/recipe.dump
    """)
    statement="""SELECT (SELECT count(*) FROM orders.orders),
        (SELECT count(*) FROM payments.payments),(SELECT count(*) FROM olist.orders),
        (SELECT count(*) FROM olist.order_items),(SELECT count(*) FROM olist.payments),
        (SELECT count(*) FROM pg_inherits WHERE inhparent='orders.orders'::regclass),
        (SELECT count(*) FROM pg_indexes WHERE indexname IN
         ('idx_orders_customer_date','idx_orders_status_date','idx_order_items_order')),
        (SELECT count(*) FROM inventory.outbox WHERE published),
        (SELECT count(*) FROM orders.outbox WHERE published),
        (SELECT count(*) FROM payments.outbox WHERE published);"""
    original=sql(statement)
    restored=dc("exec","-T","postgres","psql","-X","-U","aquasave","-At",
                "-d","verification_bc1","-v","ON_ERROR_STOP=1",code=statement)
    print("dump_restore",original,restored,flush=True)
    assert original==restored and restored.startswith("4|3|99441|112650|103886|")
    assert restored.endswith("|3|12|8|3") and int(restored.split("|")[5])>1


if __name__=="__main__":
    if len(sys.argv)>2:
        {"setup":check,"outage":outage,"saga":saga,"resume":resume}[sys.argv[2]]()
    else:
        check()
        outage()
        saga()
        restore()
