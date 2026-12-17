"""Bounded simulation inputs, Java adapter and read-only metrics."""
import hashlib
import json
import math
import os
from pathlib import Path
import random
import subprocess
import tempfile
from threading import Lock
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
TYPES=("FIRST_FIT","MAX_AVAILABLE","SMARTSTOCK")
Strategy=Literal["FIRST_FIT","MAX_AVAILABLE","SMARTSTOCK"]
WEIGHTS=("availability","capacity_headroom","unreserved_ratio","remaining_after_reservation",
         "inter_warehouse_balance","stockout_resilience")
Id=Annotated[int,Field(ge=1,le=2147483647)]
Day=Annotated[int,Field(ge=1,le=30)]


class Strict(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True,allow_inf_nan=False)


class Drop(Strict):
    action: Literal["DELIVER"]
    site: Id
    product: Id
    day: Day
    units: int=Field(ge=1,le=1000)


class Scenario(Strict):
    snapshot: str=Field(pattern="^[a-f0-9]{32}$")
    products: list[Id]=Field(min_length=1,max_length=8)
    closed: list[Id]=Field(max_length=12)
    start: Day=3
    duration: int=Field(ge=0,le=30,default=3)
    horizon: Day=10
    change: int=Field(ge=-100,le=400,default=100)
    daily: int=Field(ge=0,le=200,default=15)
    seed: int=Field(ge=0,le=2147483647,default=42)
    strategy: Strategy="SMARTSTOCK"
    drops: list[Drop]=Field(default_factory=list,max_length=30)
    budget: int=Field(ge=0,le=1000,default=100)

    @model_validator(mode="after")
    def limits(self):
        if len(set(self.products))!=len(self.products) or len(set(self.closed))!=len(self.closed):
            raise ValueError("Duplicate identifier")
        if max(self.daily,self.rate())*self.horizon>6000:
            raise ValueError("Maximum 6000 requests")
        if self.closed and self.duration and self.start>self.horizon:
            raise ValueError("Outage outside horizon")
        if any(d.day>self.horizon or d.product not in self.products for d in self.drops):
            raise ValueError("Invalid delivery")
        return self

    def rate(self):
        return (self.daily*(100+self.change)+50)//100

    def offline(self,day,site):
        return site in self.closed and self.start<=day<self.start+self.duration


def demand(q):
    # Independent daily streams keep the normal sequence as a prefix during peaks.
    events=[]
    for day in range(1,q.horizon+1):
        rng=random.Random(q.seed*100+day)
        for _ in range(q.rate()):
            events.append((day,rng.choice(sorted(q.products)),rng.randint(1,4)))
    return events


_build=None
_lock=Lock()


def java_args():
    global _build
    folder=ROOT/"services/stock-service/src/main/java/fr/aquasave/inventory/allocation"
    def binary(name):
        return str(Path(os.environ["JAVA_HOME"])/"bin"/name) if os.getenv("JAVA_HOME") else name
    with _lock:
        if _build is None:
            tmp=tempfile.TemporaryDirectory(prefix="aqua-twin-")
            subprocess.run([binary("javac"),"-encoding","UTF-8","--release","21","-d",tmp.name,
                            *map(str,folder.glob("*.java")),str(HERE/"Twin.java")],
                           timeout=40,check=True,capture_output=True)
            _build=tmp
    return [binary("java"),"-Xmx192m","-cp",_build.name,"Twin"]


def run(s,q,plans):
    sites={w["id"]:w for w in s["sites"]}
    if not set(q.products)<=set(s["products"]) or not set(q.closed)<=sites.keys():
        raise ValueError("Unknown ID")
    events=demand(q)
    lines={(p,w):s["cells"].get((p,w),(0,0)) for p in sorted(q.products) for w in sites}
    data=[q.horizon,len(sites),len(q.products),q.start,q.duration]
    for w,site in sites.items():
        data.extend((w,site["capacity"],site["used"],int(w in q.closed)))
    for (p,w),(stock,reserved) in lines.items():
        data.extend((p,w,stock,reserved))
    data.extend(s["weights"][k] for k in WEIGHTS)
    data.extend([s["threshold"],len(events)])
    for e in events:
        data.extend(e)
    data.append(len(plans))
    for strategy,drops in plans:
        data.extend((strategy,len(drops)))
        for d in drops:
            if d.site not in sites or d.product not in q.products or d.day>q.horizon:
                raise ValueError("Unknown delivery")
            data.extend((d.day,d.product,d.site,d.units))
    proc=subprocess.run(java_args(),input=" ".join(map(str,data)),text=True,capture_output=True,check=True,timeout=18)
    rows=iter(proc.stdout.splitlines())
    digest=hashlib.sha256(json.dumps(events).encode()).hexdigest()
    results=[]
    for i,(strategy,drops) in enumerate(plans):
        days=[]
        total=dict(requests=0,filled=0,wanted=0,served=0,received=0,lost=0,ruptures=0,crossings=0)
        first=None
        initial=sum(x[0] for x in lines.values())
        for day in range(1,q.horizon+1):
            idx,number,requests,filled,wanted=map(int,next(rows).split())
            if (idx,number)!=(i,day):
                raise RuntimeError("Bad timeline")
            now=dict(requests=requests,filled=filled,wanted=wanted,served=0,received=0,lost=0,ruptures=0,crossings=0)
            network={w:dict(id=w,offline=q.offline(day,w),flow=0,received=0,free=0,physical=0,cells=[]) for w in sites}
            for _ in lines:
                p,w,physical,served,received,lost,empty,cross,used=map(int,next(rows).split())
                origin,reserved=lines[p,w]
                if not reserved<=physical or not 0<=used<=sites[w]["capacity"]:
                    raise RuntimeError("Invalid stock")
                free=physical-reserved
                node=network[w]
                node["cells"].append(dict(product=p,physical=physical,reserved=reserved,free=free,
                                          critical=free<=origin*s["threshold"],served=served,received=received))
                node["free"]+=free
                node["physical"]+=physical
                node["flow"]+=served
                node["received"]+=received
                node["used"]=used
                node["utilization"]=round(100*used/sites[w]["capacity"],2)
                for k,v in zip(("served","received","lost","ruptures","crossings"),(served,received,lost,empty,cross)):
                    now[k]+=v
            for k in total:
                total[k]+=now[k]
            if now["ruptures"] and first is None:
                first=day
            nodes=list(network.values())
            remaining=sum(n["physical"] for n in nodes)
            if initial+total["received"]-total["served"]!=remaining:
                raise RuntimeError("Stock conservation")
            amounts=[n["free"] for n in nodes]
            avg=sum(amounts)/len(amounts)
            cv=round(math.sqrt(sum((a-avg)**2 for a in amounts)/len(amounts))/avg,4) if avg else None
            days.append(dict(day=day,nodes=nodes,today=now,**total,first=first,physical=remaining,
                             free=sum(amounts),accessible=sum(n["free"] for n in nodes if not n["offline"]),
                             refused=total["requests"]-total["filled"],missing=total["wanted"]-total["served"],
                             rate=round(100*total["filled"]/total["requests"],4) if total["requests"] else None,cv=cv))
        results.append(dict(strategy=strategy,sequence=digest,days=days))
    return results


def compare(s,q):
    normal=q.model_copy(update={"change":0,"closed":[],"duration":0})
    baseline=run(s,normal,[(q.strategy,q.drops)])[0]
    strategies=run(s,q,[(k,q.drops) for k in TYPES])
    return dict(normal=baseline,strategies=strategies)
