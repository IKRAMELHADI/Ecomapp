"""Digital Twin API. No business write client or persistent store."""
from datetime import datetime, timezone
from contracts import Snapshot, Result, Comparison, Analysis
import os
import secrets
import subprocess
import sys
import threading
import time
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPBearer
import httpx2 as http
from simulation import ROOT, Scenario, compare, run, WEIGHTS
from advisor import advise
sys.path.insert(0,str(ROOT/"services/orders-service"))
from aquasave_runtime import authorize, bearer

slots=threading.BoundedSemaphore(2)
cache={}
mutex=threading.Lock()
auth=HTTPBearer(auto_error=False)


def capture(source,token,demo):
    if source=="synthetic":
        sites=[dict(id=i,name=name,capacity=cap) for i,(name,cap) in enumerate(
            [("Paris Nord",300),("Lyon Est",400),("Nantes",250),("Bordeaux",300),("Lille",200)],1)]
        products={101:"Mousseur éco",102:"Douchette pluie",103:"Kit de joints",104:"Filtre céramique"}
        cells={(p,w["id"]):(32+(p*13+w["id"]*31)%35,4+(p+w["id"]*3)%10) for p in products for w in sites}
        weights=dict(zip(WEIGHTS,[.30,.15,.15,.15,.10,.15]))
        threshold=.20
    else:
        with http.Client(base_url=os.environ["INVENTORY_URL"],headers={"Authorization":token},
                         trust_env=False,timeout=6) as client:
            def read(path):
                response=client.get(path)
                response.raise_for_status()
                return response.json()
            sites=[dict(id=w["id"],name=w["name"],capacity=w["capacity_units"]) for w in read("/v1/warehouses")]
            cells={(x["product_id"],x["warehouse_id"]):(x["quantity"],x["reserved_quantity"])
                   for x in read("/v1/inventory")}
            products={p:f"Produit {p}" for p,w in sorted(cells)}
            if not products or not sites or len(products)>8 or len(sites)>12:
                raise HTTPException(422,"Périmètre requis de 1 à 8 produits et 1 à 12 sites")
            params=client.post("/v1/inventory/allocation/compare",json={"product_id":min(products),"quantity":1})
            params.raise_for_status()
            weights=params.json()["weights"]
            threshold=params.json()["threshold"]
    for site in sites:
        site["used"]=sum(q for (p,w),(q,r) in cells.items() if w==site["id"])
        if not 0<=site["used"]<=site["capacity"] or site["capacity"]<=0:
            raise ValueError("Invalid site")
    if any(not 0<=r<=q or w not in {x["id"] for x in sites} for (p,w),(q,r) in cells.items()):
        raise ValueError("Invalid inventory")
    return dict(sites=sites,products=products,cells=cells,weights=weights,threshold=threshold,
                captured=datetime.now(timezone.utc).isoformat(),source=source,synthetic=demo or source=="synthetic")


def install(app,demo=False):
    def identity(request:Request,_=Depends(auth)):
        if demo:
            role=getattr(request.state,"role",None)
            if role not in ("admin","logistics","analyst"):
                raise HTTPException(403)
            headers=[bearer("twin-demo",[role])]
            owner=request.cookies.get("ss")
        else:
            headers=request.headers.getlist("authorization")
            owner=None
        # BC1 human read roles, including denial of technical identities.
        status=authorize(headers,"orders","GET")
        if status:
            raise HTTPException(status)
        if not demo:
            import jwt
            owner=jwt.decode(headers[0].split()[1],os.environ["AQUASAVE_JWT_SECRET"],algorithms=["HS256"],
                             audience="aquasave-api",issuer="aquasave-auth")["sub"]
        return owner,headers[0]

    errors={code:{"description":msg} for code,msg in [(401,"JWT invalide"),(403,"Accès interdit"),
            (404,"Capture expirée ou inaccessible"),(429,"Limite de concurrence"),(503,"Service indisponible")]}

    @app.get("/api/twin/snapshot",response_model=Snapshot,responses=errors)
    def snapshot(source:Literal["inventory","synthetic"]="inventory",user=Depends(identity)):
        try:
            state=capture(source,user[1],demo)
        except (KeyError,ValueError,http.HTTPError):
            raise HTTPException(503,"Capture impossible") from None
        key=secrets.token_hex(16)
        with mutex:
            if len(cache)>=32:
                cache.pop(next(iter(cache)))
            cache[key]=(user[0],time.monotonic()+900,state)
        return dict(snapshot=key,**{k:v for k,v in state.items() if k!="cells"},
                    stock=[dict(product=p,site=w,physical=q,reserved=r,free=q-r) for (p,w),(q,r) in state["cells"].items()])

    def execute(operation,q:Scenario,user):
        with mutex:
            owner,until,state=cache.get(q.snapshot,(None,0,None))
        if owner!=user[0] or time.monotonic()>=until:
            raise HTTPException(404,"Instantané expiré ou inaccessible")
        if not slots.acquire(False):
            raise HTTPException(429,"Deux simulations sont déjà en cours")
        try:
            return operation(state,q)
        except ValueError:
            raise HTTPException(422,"Paramètres incompatibles avec la capture") from None
        except (subprocess.SubprocessError,OSError):
            raise HTTPException(503,"Moteur indisponible") from None
        finally:
            slots.release()

    @app.post("/api/twin/simulate",response_model=Result,responses=errors)
    def simulate(q:Scenario,user=Depends(identity)):
        return execute(lambda s,p:run(s,p,[(p.strategy,p.drops)])[0],q,user)

    @app.post("/api/twin/compare",response_model=Comparison,responses=errors)
    def comparison(q:Scenario,user=Depends(identity)):
        return execute(compare,q,user)

    @app.post("/api/twin/advisor",response_model=Analysis,responses=errors)
    def advisor(q:Scenario,user=Depends(identity)):
        return execute(advise,q,user)


app=FastAPI(title="AquaSave Digital Twin",version="1.0",docs_url=None,redoc_url=None,openapi_url=None)
install(app)
