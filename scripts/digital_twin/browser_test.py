"""Chrome with real isolated Catalog/Inventory and read-only database checks."""
import json
import os
from pathlib import Path
import secrets
import sys
import time
from threading import Thread

import uvicorn
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts/smartstock"))
from demo import sandbox,ROLES
SHOTS=ROOT/"docs/assets/digital-twin"
SHOTS.mkdir(exist_ok=True,parents=True)


def inspect(platform):
    with platform["connect"]() as db:
        return {t:db.execute("SELECT * FROM "+t+" ORDER BY 1,2").fetchall() for t in
                ("inventory.stock","inventory.stock_reservations","orders.orders","payments.payments",
                 "orders.outbox","inventory.outbox","payments.outbox")}


def test(browser,platform,passwords,url):
    page=browser.new_page(viewport={"width":1500,"height":1080},locale="fr-FR")
    page.set_default_timeout(20000)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    def click(text):
        page.get_by_text(text,exact=True).first.click()
    def shot(name):
        page.screenshot(path=str(SHOTS/(name+".png")),full_page=True)
    def login(role):
        page.goto(url)
        page.locator('[name=role]').select_option(role)
        page.locator('[name=password]').fill(passwords[role])
        click("Ouvrir l’espace")
    def ready():
        expect(page.locator(".node")).to_have_count(5)
        expect(page.locator('#status')).to_be_empty()
        assert page.locator("aqua-smartstock").evaluate("""el=>{
          const box=el.shadowRoot.querySelector('.links').getBoundingClientRect()
          return [...el.shadowRoot.querySelectorAll('.node')].every((item,i)=>{
            const r=item.getBoundingClientRect()
            return Math.abs(r.y+r.height/2-box.y-(i+.5)*70)<2
          })
        }""")
    def simulate():
        with page.expect_response("**/api/twin/compare") as r:
            click("Lancer la simulation")
        assert r.value.ok
        ready()
        return r.value.json()
    headers={"X-AquaSave":"smartstock"}
    assert page.request.get(url+"/api/twin/snapshot",headers=headers).status==401
    login("shop")
    expect(page.locator(".product")).to_have_count(4)
    assert page.request.get(url+"/api/twin/snapshot",headers=headers).status==403
    before=inspect(platform)
    login("analyst")
    expect(page.locator(".hero h2")).to_be_visible()
    page.route("**/api/twin/snapshot?*",lambda r:r.fulfill(status=503),times=1)
    click("◇ Digital Twin")
    expect(page.locator("#status")).to_contain_text("indisponible")
    with page.expect_response("**/api/twin/compare") as first:
        click("Actualiser")
        expect(page.locator("#status")).not_to_be_empty()
    assert first.value.ok
    ready()
    click("Début")
    expect(page.locator("#day")).to_have_text("Initial")
    shot("initial")
    page.select_option("[name=preset]","0")
    normal=simulate()
    assert normal["normal"]==normal["strategies"][2]
    page.select_option("[name=preset]","3")
    page.fill("[name=change]","120")
    result=simulate()
    assert len({x["sequence"] for x in result["strategies"]})==1
    expect(page.locator(".node.state3")).to_have_count(1)
    page.locator(".node.state3").click()
    expect(page.locator("#site h3")).to_have_text("Lyon Est")
    shot("crise")
    page.locator("#map").screenshot(path=str(SHOTS/"reseau.png"))
    click("Lecture")
    expect(page.locator("#day")).to_have_text("Jour 4")
    click("Pause")
    page.locator("#time").press("End")
    expect(page.locator("#day")).to_have_text("Jour 10")
    expect(page.locator(".node.state3")).to_have_count(0)
    page.fill("[name=budget]","90")
    with page.expect_response("**/api/twin/advisor") as response:
        click("Analyser et proposer des solutions")
    advice=response.value.json()
    assert advice["mode"]=="rules"
    expect(page.get_by_text("Analyse par règles")).to_be_visible()
    expect(page.locator("#solutions section")).to_have_count(len(advice["ranked"]))
    shot("advisor")
    page.locator(".advisor").screenshot(path=str(SHOTS/"solutions.png"))
    click("Voir ce scénario")
    expect(page.locator("#map")).to_be_visible()
    assert page.locator("#config [name=strategy]").input_value()==advice["ranked"][0]["strategy"]
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    shot("mobile")
    with page.expect_response("**/api/twin/compare"):
        page.select_option("#source","synthetic")
    ready()
    click("◇ SmartStock")
    expect(page.locator(".hero h2")).to_be_visible()
    after=inspect(platform)
    assert before==after and not errors,errors
    return dict(browser=browser.version,url=url,unchanged=True,rows={k:len(v) for k,v in after.items()},
                normal=normal["normal"]["days"][-1]["rate"],crisis=result["strategies"][2]["days"][-1]["rate"],
                corrections=[dict(strategy=p["strategy"],extra=p["extra"],rate=p["result"]["days"][-1]["rate"],
                                  gain=p["gain"]) for p in advice["ranked"]],advisor=advice["mode"],mobile=390)


if __name__=="__main__":
    os.environ.pop("TWIN_LLM_URL",None)
    passwords={r:secrets.token_urlsafe(24) for r in ROLES}
    port=8765
    with sandbox(passwords,port) as (app,platform):
        server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,access_log=False))
        thread=Thread(target=server.run,daemon=True)
        thread.start()
        try:
            for _ in range(120):
                if server.started:break
                time.sleep(.1)
            assert server.started
            with sync_playwright() as pw:
                with pw.chromium.launch(channel=os.getenv("SS_BROWSER","chrome") or None,headless=True) as browser:
                    proof=test(browser,platform,passwords,f"http://127.0.0.1:{port}")
        finally:
            server.should_exit=True
            thread.join(10)
    (ROOT/"docs/preuves/validation/digital_twin_chrome.json").write_text(json.dumps(proof,indent=2)+"\n")
    print("Chrome passed",proof)
