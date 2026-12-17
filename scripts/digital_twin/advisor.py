"""Only closed, typed proposals cross the trust boundary. No model-generated KPI."""
import json
import os
from typing import Literal
from urllib.parse import urlparse
import httpx2 as http
from pydantic import Field
from simulation import Strict, Drop, Strategy, TYPES, run


class Proposal(Strict):
    strategy: Strategy
    justification: Literal["BALANCE","AVAILABILITY","BUFFER","DIVERT"]
    actions: list[Drop]=Field(max_length=5)


class Advice(Strict):
    diagnostic: Literal["PEAK","OUTAGE","SHORTAGE","FRAGMENTATION","STABLE"]
    proposals: list[Proposal]=Field(min_length=1,max_length=3)


def aggregate(s,q,base):
    daily=base["days"]
    return dict(horizon=q.horizon,change=q.change,start=q.start,duration=q.duration,offline=q.closed,
                products=q.products,budget=q.budget,strategy=q.strategy,threshold=s["threshold"],
                planned=[d.model_dump() for d in q.drops],
                sites=[dict(id=w["id"],room=w["capacity"]-w["used"],
                            available=[s["cells"].get((p,w["id"]),(0,0))[0]-s["cells"].get((p,w["id"]),(0,0))[1]
                                       for p in q.products]) for w in s["sites"]],
                daily=[{k:d[k] for k in ("day","free","accessible","refused","ruptures","wanted","served")} for d in daily],
                depleted=[[n["id"],c["product"]] for n in daily[-1]["nodes"] for c in n["cells"] if not c["free"]])


def llm(context):
    url=os.getenv("TWIN_LLM_URL","").rstrip("/")
    model=os.getenv("TWIN_LLM_MODEL")
    parsed=urlparse(url)
    if not model or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or not (
            parsed.scheme=="https" or parsed.scheme=="http" and parsed.hostname in ("localhost","127.0.0.1","::1")):
        raise ValueError("Provider disabled")
    headers={}
    if key:=os.getenv("TWIN_LLM_KEY"):
        headers["Authorization"]="Bearer "+key
    prompt=("Analyse logistique. Choisis la cause dominante et propose 1 à 3 corrections distinctes. "
            "Justifie par BALANCE (équilibre), BUFFER (marge), DIVERT (autre site) ou AVAILABILITY (disponibilité). "
            "Par proposition, change la stratégie ou ajoute des livraisons DELIVER, dans le budget supplémentaire "
            "et la place libre du site actif. Jours à partir de 1. available suit products. "
            "Aucun gain prédit. Réponds uniquement en JSON conforme à ce schéma : "+json.dumps(Advice.model_json_schema()))
    body=dict(model=model,temperature=0,max_tokens=max(128,min(1800,int(os.getenv("TWIN_LLM_TOKENS","900")))),
              response_format={"type":"json_object"},messages=[dict(role="system",content=prompt),
                                                               dict(role="user",content=json.dumps(context))])
    with http.Client(timeout=max(1,min(30,float(os.getenv("TWIN_LLM_TIMEOUT","12")))),trust_env=False) as client:
        response=client.post(url+"/chat/completions",headers=headers,json=body)
        response.raise_for_status()
        if len(response.content)>65536:
            raise ValueError("Too large")
        content=response.json()["choices"][0]["message"]["content"]
        return Advice.model_validate_json(content)


def rules(s,q,base):
    end=base["days"][-1]
    diagnostic=("OUTAGE" if q.closed and q.duration else "PEAK" if q.change>0 else "SHORTAGE") if end["refused"] else "STABLE"
    alternatives=[Proposal(strategy=t,justification="BALANCE" if t=="SMARTSTOCK" else "AVAILABILITY",actions=[])
                  for t in TYPES if t!=q.strategy]
    actions=[]
    left=q.budget
    for w in sorted(s["sites"],key=lambda w:w["used"]-w["capacity"]):
        site=w["id"]
        if q.offline(1,site):
            continue
        room=w["capacity"]-w["used"]-sum(d.units for d in q.drops if d.day==1 and d.site==site)
        for p in sorted(q.products,key=lambda p:sum(c["free"] for n in end["nodes"] for c in n["cells"] if c["product"]==p)):
            units=min(room,left,max(1,q.budget//len(q.products)))
            if units>0 and len(actions)<5:
                actions.append(Drop(action="DELIVER",site=site,product=p,day=1,units=units))
                room-=units
                left-=units
    if actions:
        alternatives.append(Proposal(strategy=q.strategy,justification="BUFFER",actions=actions))
    return Advice(diagnostic=diagnostic,proposals=alternatives)


def verify(s,q,base,advice):
    plans=[]
    sites={w["id"]:w for w in s["sites"]}
    for p in advice.proposals:
        if sum(d.units for d in p.actions)>q.budget or (not p.actions and p.strategy==q.strategy):
            raise ValueError("Budget or no change")
        for d in p.actions:
            if d.site not in sites or d.product not in q.products or d.day>q.horizon or q.offline(d.day,d.site):
                raise ValueError("Invalid action")
        plans.append((p.strategy,q.drops+p.actions))
    if len(set(p.model_dump_json(exclude={"justification"}) for p in advice.proposals))!=len(plans):
        raise ValueError("Duplicate proposal")
    results=run(s,q,plans)
    end=base["days"][-1]
    items=[]
    for p,r in zip(advice.proposals,results):
        if r["sequence"]!=base["sequence"]:
            raise RuntimeError("Demand changed")
        for day in {d.day for d in p.actions}:
            for n in r["days"][day-1]["nodes"]:
                expected=sum(d.units for d in q.drops+p.actions if d.site==n["id"] and d.day==day)
                if any(d.site==n["id"] and d.day==day for d in p.actions) and n["received"]!=expected:
                    raise ValueError("Capacity")
        new=r["days"][-1]
        items.append(dict(**p.model_dump(),result=r,extra=sum(d.units for d in p.actions),
                          actual_delta=new["received"]-end["received"],gain=new["filled"]-end["filled"],
                          ruptures_delta=new["ruptures"]-end["ruptures"]))
    return sorted(items,key=lambda i:(-i["result"]["days"][-1]["filled"],i["result"]["days"][-1]["ruptures"],i["extra"]))


def advise(s,q):
    base=run(s,q,[(q.strategy,q.drops)])[0]
    try:
        advice=llm(aggregate(s,q,base))
        ranked=verify(s,q,base,advice)
        mode="LLM"
    except (ValueError,TypeError,KeyError,IndexError,http.HTTPError,OverflowError):
        advice=rules(s,q,base)
        ranked=verify(s,q,base,advice)
        mode="rules"
    return dict(mode=mode,diagnostic=advice.diagnostic,ranked=ranked)
