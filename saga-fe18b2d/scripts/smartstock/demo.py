"""Loopback-only merchant sandbox. No Gateway emulation or customer identity mapping."""
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from wsgiref.simple_server import make_server, WSGIRequestHandler
from uuid import UUID
import argparse
import getpass
import json
import os
import secrets
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"services/orders-service/tests"), str(ROOT/"services/orders-service")]
from conftest import temporary_platform, free_port
from aquasave_runtime import bearer
from django.core.wsgi import get_wsgi_application
from fastapi import FastAPI, Request, HTTPException, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, PositiveInt
import httpx2 as http
import uvicorn

WEB = ROOT/"scripts/smartstock/ui"
ROLES = ("admin","analyst","logistics","shop")


def seed(platform):
    products = platform["products"]
    for i,(name,price,description) in enumerate([
        ("Mousseur éco","750","Embout compact pour robinet de cuisine."),
        ("Douchette pluie","2990","Pommeau de douche à débit réglable."),
        ("Kit de joints","490","Assortiment pour les raccords du quotidien."),
        ("Filtre céramique","1450","Cartouche de remplacement lavable.")],101):
        products.update_one({"product_id":i},{"$set":dict(name=name,description=description,
            category="Équipement",price_cents=int(price),active=True,attributes={})},upsert=True)
    with platform["connect"]() as db, db.transaction():
        db.execute("INSERT INTO orders.customers(id,name,email) VALUES(1,'Sandbox','test@example.invalid')")
        for i,(city,cap,rows) in enumerate([
            ("Paris Nord",300,[(48,25),(24,3),(90,13),(32,6)]),
            ("Lyon Est",400,[(65,6),(62,8),(72,9),(42,3)]),
            ("Nantes",250,[(68,7),(53,44),(76,8),(48,7)]),
            ("Bordeaux",300,[(9,6),(56,5),(85,12),(30,24)]),
            ("Lille",200,[(10,10),(32,6),(40,4),(30,2)])],1):
            db.execute("INSERT INTO inventory.warehouses VALUES (%s,%s,%s)",(i,city,cap))
            for product,(quantity,reserved) in enumerate(rows,101):
                db.execute("INSERT INTO inventory.stock VALUES (%s,%s,%s,%s)",(product,i,quantity,reserved))


class Demand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    product_id: PositiveInt
    quantity: PositiveInt


class Checkout(Demand):
    unit_price_cents: PositiveInt


def app_for(port, orders, passwords):
    app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    sys.path.insert(0,str(ROOT/"scripts/digital_twin"))
    from api import install
    install(app,demo=True)
    sessions = {}
    inv = os.environ["INVENTORY_URL"]
    client = http.Client(timeout=12,trust_env=False)

    @app.middleware("http")
    async def restrict(request:Request, call_next):
        if request.headers.get("host") != f"127.0.0.1:{port}":
            return Response(status_code=403)
        if request.url.path.startswith("/api/"):
            if request.headers.get("x-aquasave")!="smartstock":
                return Response(status_code=403)
            if request.url.path!="/api/login":
                role,until=sessions.get(request.cookies.get("ss"),(None,0))
                if time.monotonic()>=until:
                    return Response(status_code=401)
                if request.url.path in ("/api/overview","/api/recommend","/api/benchmark") and role=="shop":
                    return Response(status_code=403)
                if request.url.path in ("/api/checkout","/api/availability") and role!="shop":
                    return Response(status_code=403)
                request.state.role=role
        try:
            res=await call_next(request)
        except (http.HTTPError,ValueError,KeyError):
            return Response(status_code=503)
        res.headers["Cache-Control"]="no-store"
        res.headers["Content-Security-Policy"]="default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
        return res

    @app.post("/api/login")
    async def login(request:Request,response:Response):
        data=await request.json()
        role=data.get("role")
        if role not in passwords or not secrets.compare_digest(passwords[role].encode(),str(data.get("password","")).encode()):
            raise HTTPException(403)
        sid=secrets.token_urlsafe(32)
        sessions[sid]=(role,time.monotonic()+3600)
        response.set_cookie("ss",sid,httponly=True,samesite="strict",max_age=3600)
        return {"role":role}

    def catalog():
        r=client.post(os.environ["CATALOG_URL"]+"/graphql",json={"query":
            "{ products(active:true) { product_id name price_cents description } }"})
        r.raise_for_status()
        return sorted([{**p,"product_id":int(p["product_id"])} for p in r.json()["data"]["products"]],
                      key=lambda p:p["product_id"])

    def inventory(role,path,payload=None):
        headers={"Authorization":bearer("sandbox",[role])}
        r=client.get(inv+path,headers=headers) if payload is None else client.post(inv+path,json=payload,headers=headers)
        r.raise_for_status()
        return r.json()

    @app.get("/api/products")
    def products():
        return catalog()

    @app.get("/api/overview")
    def overview(request:Request):
        role=request.state.role
        return dict(stock=inventory(role,"/v1/inventory"),warehouses=inventory(role,"/v1/warehouses"))

    @app.post("/api/recommend")
    def compare(request:Request,body:Demand):
        return inventory(request.state.role,"/v1/inventory/allocation/compare",body.model_dump())

    @app.get("/api/benchmark")
    def benchmark():
        file=ROOT/"docs/preuves/validation/smartstock_benchmark.json"
        if not file.exists():
            raise HTTPException(404)
        data=json.loads(file.read_bytes())
        runs=data["runs"]
        return dict(summary=data["summary"], executions=len(runs), decisions=sum(r["n"] for r in runs),
                    scenarios=len({r["scenario"] for r in runs}), oversold=sum(r["oversold"] for r in runs))

    @app.post("/api/availability")
    def availability(body:Demand):
        decision=inventory("analyst","/v1/inventory/allocation/recommend",body.model_dump())
        return {"available":decision["recommended_warehouse_id"] is not None}

    @app.post("/api/checkout")
    def checkout(request:Request,body:Checkout):
        # Private demo only. Fixed fixture customer, no general order read or lookup.
        try:
            key=str(UUID(request.headers["idempotency-key"]))
        except (KeyError,ValueError):
            raise HTTPException(400)
        # Submit the displayed price. Orders checks it against Catalog before writing.
        r=client.post(orders+"/v1/orders",json=dict(**body.model_dump(),customer_id=1,
            currency="EUR"),headers={
            "Authorization":bearer("sandbox-merchant",["admin"]),"Idempotency-Key":key})
        if r.status_code not in (200,201):
            return Response(status_code=r.status_code)
        data=r.json()
        confirmed=data["stage"]=="confirmed" and data["status"]=="paid"
        if not confirmed and data["stage"] != "released":
            return Response(status_code=503)
        return dict(confirmed=confirmed,optimized=confirmed and data.get("allocation_strategy")=="SMARTSTOCK")

    @app.get("/")
    def page():
        return FileResponse(WEB/"index.html")

    @app.get("/{name}")
    def asset(name:str):
        if name not in ("app.js","style.css","twin.js","twin.css"):
            raise HTTPException(404)
        return FileResponse(WEB/name)
    return app


class Quiet(WSGIRequestHandler):
    def log_message(self,*args):
        pass


@contextmanager
def sandbox(passwords,port):
    with temporary_platform() as platform:
        seed(platform)
        with make_server("127.0.0.1",0,get_wsgi_application(),handler_class=Quiet) as orders:
            thread=Thread(target=orders.serve_forever,daemon=True)
            thread.start()
            try:
                yield app_for(port,"http://127.0.0.1:"+str(orders.server_port),passwords),platform
            finally:
                orders.shutdown()
                thread.join()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",default=8765,type=int)
    args=parser.parse_args()
    passwords={r:getpass.getpass("Mot de passe temporaire "+r+" (vide pour désactiver) : ") for r in ROLES}
    with sandbox({r:p for r,p in passwords.items() if p},args.port) as (app,_):
        uvicorn.run(app,host="127.0.0.1",port=args.port,access_log=False)
