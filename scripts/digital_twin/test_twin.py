import copy
import json
import os
import secrets
import unittest
from unittest.mock import patch,MagicMock

from fastapi.testclient import TestClient
from pydantic import ValidationError
import api
import advisor
import simulation as sim
from aquasave_runtime import bearer


def scenario(**fields):
    return sim.Scenario(**dict(dict(snapshot="0"*32,products=[101],closed=[],horizon=4,daily=10),**fields))


def result(s,q):
    return sim.run(s,q,[(q.strategy,q.drops)])[0]


class Simulation(unittest.TestCase):
    def setUp(self):
        self.s=api.capture("synthetic","",True)
        self.s["sites"]=[dict(id=1,name="site",capacity=20,used=12)]
        self.s["cells"]={(101,1):(12,2)}

    def test_paired(self):
        s=self.s
        before=copy.deepcopy(s)
        q=scenario(horizon=30,change=200)
        a=sim.compare(s,q)
        self.assertEqual(a,sim.compare(s,q))
        self.assertEqual(before,s)
        self.assertEqual(len({r["sequence"] for r in a["strategies"]}),1)
        for r in a["strategies"]:
            for d in r["days"]:
                self.assertEqual(d["physical"],12+d["received"]-d["served"])
                self.assertGreaterEqual(d["physical"],2)
                self.assertEqual(d["wanted"],d["served"]+d["missing"])
            self.assertEqual(d["day"],30)
            self.assertGreater(d["refused"],0)
            self.assertEqual(d["first"],1)
            self.assertEqual(d["crossings"],1)

    def test_zero(self):
        d=result(self.s,scenario(change=-100))["days"][-1]
        self.assertIsNone(d["rate"])
        self.assertEqual(d["requests"],0)
        self.s["cells"]={(101,1):(0,0)}
        self.s["sites"][0]["used"]=0
        d=result(self.s,scenario())["days"][-1]
        self.assertEqual((d["served"],d["ruptures"],d["rate"]),(0,0,0))

    def test_closed_capacity_recovery(self):
        drops=[sim.Drop(action="DELIVER",day=i,units=50,site=1,product=101) for i in [1,2]]
        a,b,*_=result(self.s,scenario(closed=[1],start=1,duration=1,drops=drops))["days"]
        self.assertEqual((a["physical"],a["accessible"],a["received"],a["lost"]),(12,0,0,50))
        self.assertEqual(b["received"],8)
        self.assertGreater(b["served"],0)
        self.assertFalse(b["nodes"][0]["offline"])

    def test_limits(self):
        for args in [dict(horizon=31),dict(daily=201),dict(products=list(range(1,10))),
                     dict(daily=200,horizon=30,change=400),dict(products=[]),dict(change=-101)]:
            with self.assertRaises(ValidationError):
                scenario(**args)


class Advisor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s=api.capture("synthetic","",True)
        cls.q=scenario(closed=[2],start=1,budget=30)
        cls.base=result(cls.s,cls.q)
        cls.data=dict(diagnostic="OUTAGE",proposals=[dict(strategy="MAX_AVAILABLE",justification="BUFFER",
                      actions=[dict(action="DELIVER",day=1,site=1,product=101,units=20)])])

    def test_strict(self):
        for key,v in [("units",-1),("units",31),("units","1"),("day",5),("site",9),("site",2),
                      ("product",999),("action","EXEC"),("sql","invalid"),("change",-100)]:
            payload=copy.deepcopy(self.data)
            payload["proposals"][0]["actions"][0][key]=v
            with self.assertRaises(ValueError):
                advisor.verify(self.s,self.q,self.base,advisor.Advice.model_validate(payload))
        for data in ["{",json.dumps({**self.data,"gain":900}),json.dumps({**self.data,"proposals":self.data["proposals"]*4})]:
            with self.assertRaises(ValueError):
                advisor.Advice.model_validate_json(data)

    def test_capacity(self):
        payload=copy.deepcopy(self.data)
        payload["proposals"][0]["actions"][0]["site"]=5
        with self.assertRaises(ValueError):
            advisor.verify(self.s,self.q,self.base,advisor.Advice.model_validate(payload))

    def test_model_double(self):
        fake=MagicMock()
        fake.content=b"{}"
        fake.json.return_value={"choices":[{"message":{"content":json.dumps(self.data)}}]}
        with patch.dict(os.environ,TWIN_LLM_URL="http://localhost:9000/v1",TWIN_LLM_MODEL="fake",
                        TWIN_LLM_KEY="marker",AQUASAVE_JWT_SECRET="private-marker"),patch.object(advisor.http.Client,"post",return_value=fake) as post:
            out=advisor.advise(self.s,self.q)
            self.assertEqual(out["mode"],"LLM")
            item=out["ranked"][0]
            self.assertEqual(item["gain"],item["result"]["days"][-1]["filled"]-self.base["days"][-1]["filled"])
            sent=json.dumps(post.call_args.kwargs["json"])
            for forbidden in ["marker","Bearer","Lyon",self.q.snapshot]:
                self.assertNotIn(forbidden,sent)
            fake.json.return_value={"choices":[{"message":{"content":"invalid command"}}]}
            self.assertEqual(advisor.advise(self.s,self.q)["mode"],"rules")

    def test_fallback(self):
        with patch.dict(os.environ,TWIN_LLM_URL=""):
            expected=advisor.advise(self.s,self.q)
            self.assertEqual(expected["mode"],"rules")
        for error in (advisor.http.TimeoutException("timeout"),advisor.http.ConnectError("offline")):
            with patch.object(advisor,"llm",side_effect=error):
                self.assertEqual(advisor.advise(self.s,self.q),expected)
        scores=[(x["gain"],-x["ruptures_delta"]) for x in expected["ranked"]]
        self.assertEqual(scores,sorted(scores,reverse=True))


class Access(unittest.TestCase):
    def test_permissions(self):
        with patch.dict(os.environ,AQUASAVE_JWT_SECRET=secrets.token_urlsafe(48)),TestClient(api.app) as c:
            url="/api/twin/snapshot?source=synthetic"
            def auth(sub,roles,**opts):
                return {"Authorization":bearer(sub,roles,**opts)}
            for role in ["admin","analyst","logistics"]:
                r=c.get(url,headers=auth("person",role))
                self.assertEqual(r.status_code,200)
            for sub,roles in [("dashboard","service_account"),("orders","service_account"),("dashboard","admin"),
                              ("person",["service_account","admin"]),("person","customer"),("person","catalog_manager"),
                              ("person",["customer","admin"])]:
                self.assertEqual(c.get(url,headers=auth(sub,roles)).status_code,403)
            for headers in [{},{"Authorization":"Bearer bad"},auth("person","admin",exp=1),
                            auth("person","admin",aud="wrong"),auth("person","admin",iss="wrong"),auth("person","admin",role="admin")]:
                self.assertEqual(c.get(url,headers=headers).status_code,401)
            body=scenario(snapshot=r.json()["snapshot"]).model_dump()
            path="/api/twin/simulate"
            self.assertEqual(c.post(path,headers=auth("other","admin"),json=body).status_code,404)
            self.assertEqual(c.post(path,headers=auth("person","analyst"),json=body).status_code,200)
            with api.slots,api.slots:
                self.assertEqual(c.post(path,headers=auth("person","analyst"),json=body).status_code,429)
