"""Run with the Orders interpreter, a Chrome installation and Playwright."""
from demo import ROOT, sandbox, free_port, ROLES
from threading import Thread
from pathlib import Path
import json
import os
import secrets
import time

from playwright.sync_api import sync_playwright, expect
import uvicorn

SHOTS=ROOT/"docs/assets/smartstock"
SHOTS.mkdir(exist_ok=True,parents=True)
results={}


def exercise(browser,port,credentials,platform):
    page=browser.new_page(viewport={"width":1440,"height":1080},locale="fr-FR")
    errors=[]
    page.on("response", lambda r: print(r.status,r.url.split("?")[0],flush=True) if r.status>=400 else None)
    page.on("pageerror",lambda e: errors.append(str(e)))
    origin=f"http://127.0.0.1:{port}"
    page.set_default_timeout(12000)
    def login(role):
        page.goto(origin)
        page.locator('[name=role]').select_option(role)
        page.locator('[name=password]').fill(credentials[role])
        page.get_by_text("Ouvrir l’espace").click()
    def click(text):
        page.get_by_text(text,exact=True).first.click()
    def shot(name):
        page.screenshot(path=str(SHOTS/(name+".png")),full_page=True)
    def sql(stmt):
        with platform["connect"]() as db:
            return db.execute(stmt).fetchall()
    def stock():
        return sql("SELECT * FROM inventory.stock ORDER BY 1,2")
    before=stock()
    headers={"X-AquaSave":"smartstock"}
    assert page.request.get(origin+"/api/overview",headers=headers).status==401
    # Isolate the two failure states, then restore the real Catalog for all captures.
    page.route("**/api/products", lambda route: route.fulfill(status=503), times=1)
    login("analyst")
    expect(page.get_by_text("Données indisponibles.",exact=False)).to_be_visible()
    page.route("**/api/products", lambda route: route.fulfill(json=[]), times=1)
    click("Réessayer")
    expect(page.get_by_text("Aucun produit actif.")).to_be_visible()
    login("analyst")
    expect(page.locator(".hero h2")).to_be_visible()
    results["selected"]=page.locator(".hero h2").inner_text()
    assert page.request.post(origin+"/api/checkout",headers=headers,data={"product_id":101,"quantity":1}).status==403
    shot("pilotage")
    click("Comprendre le score")
    expect(page.locator(".explain")).to_have_count(6)
    snapshot=page.locator("aqua-smartstock").evaluate("el=>el.params")
    assert len(snapshot["decisions"])==3
    sites=[sorted((r["warehouse_id"],r["available_quantity"]) for r in d["candidates"]+d["excluded_candidates"]) for d in snapshot["decisions"]]
    assert sites[0]==sites[1]==sites[2]
    import math
    for d in snapshot["decisions"]:
        for row in d["candidates"]:
            assert math.isclose(sum(row["score_breakdown"].values()),row["score"])
            for k,v in row["criteria"].items():
                assert math.isclose(v*snapshot["weights"][k],row["score_breakdown"][k])
    score=next(d["score"] for d in snapshot["decisions"] if d["strategy"]=="SMARTSTOCK")
    parts=[float(v.replace(",", ".")) for v in page.locator(".bars b").all_text_contents()]
    assert len(parts)==6 and round(sum(parts),2)==round(score*100,2)
    results.update(raw_points=score*100,displayed_parts=parts,weights=snapshot["weights"])
    shot("criteres")
    click("Comparer les six critères par site")
    expect(page.locator("details table")).to_be_visible()
    click("Stratégies")
    expect(page.locator(".three article")).to_have_count(3)
    expect(page.get_by_text("Choix différent",exact=False)).to_be_visible()
    shot("strategies")
    click("Benchmark")
    expect(page.locator("tbody tr")).to_have_count(6)
    page.select_option('select[name=metric]',"critical_crossings")
    assert page.locator("aqua-smartstock").evaluate("el=>el.report.decisions")==19980000
    shot("mesures")
    click("Pilotage")
    for strategy,city in (("0","Paris Nord"),("1","Nantes"),("2","Lyon Est")):
        page.select_option('select[name=strategy]',strategy)
        click("Calculer")
        expect(page.locator(".hero h2")).to_have_text(city)
    page.locator('input[name=quantity]').fill("500")
    click("Calculer")
    expect(page.get_by_text("Stock insuffisant.",exact=False)).to_be_visible()
    assert stock()==before
    for role in ("admin","logistics"):
        login(role)
        expect(page.locator(".hero h2")).to_be_visible()
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator(".scroll").first.evaluate("node=>node.scrollWidth<=node.clientWidth")
    shot("mobile")
    for tab in ("Stratégies","Benchmark"):
        click(tab)
        expect(page.locator(".three article" if tab=="Stratégies" else "tbody tr").first).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert sql("SELECT count(*) FROM inventory.stock_reservations")==[(0,)]
    page.set_viewport_size({"width":1280,"height":800})
    login("shop")
    expect(page.locator(".product")).to_have_count(4)
    for endpoint in ("overview","benchmark"):
        assert page.request.get(origin+"/api/"+endpoint,headers=headers).status==403
    assert page.request.post(origin+"/api/recommend",headers=headers,data={"product_id":101,"quantity":1}).status==403
    click("Mousseur éco")
    page.locator('[name=quantity]').fill("500")
    click("Vérifier la disponibilité")
    expect(page.get_by_text("Quantité indisponible.",exact=False)).to_be_visible()
    page.locator('[name=quantity]').fill("12")
    click("Vérifier la disponibilité")
    expect(page.get_by_text("Ajouter au panier")).to_be_visible()
    shot("disponibilite")
    assert page.request.post(origin+"/api/checkout",headers={**headers,"Idempotency-Key":"ba2f37de-441b-4516-aa22-db6d6c6df49a"},
            data={"product_id":101,"quantity":12,"unit_price_cents":1}).status==409
    assert page.request.post(origin+"/api/checkout",headers=headers,
            data={"product_id":101,"quantity":12,"unit_price_cents":750,"customer_id":2}).status==422
    assert stock()==before
    click("Ajouter au panier")
    shot("panier")
    with page.expect_response("**/api/checkout") as receipt:
        click("Confirmer la commande")
    expect(page.get_by_text("Expédition optimisée par SmartStock")).to_be_visible()
    assert receipt.value.json()=={"confirmed":True,"optimized":True}
    expect(page.locator(".journey li")).to_have_count(4)
    shot("confirmation")
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    shot("confirmation-mobile")
    page.set_viewport_size({"width":1280,"height":800})
    key=receipt.value.request.headers["idempotency-key"]
    replay=page.request.post(origin+"/api/checkout",headers={**headers,"Idempotency-Key":key},
                             data={"product_id":101,"quantity":12,"unit_price_cents":750})
    assert replay.json()==receipt.value.json()
    assert sql("SELECT count(*) FROM orders.orders")==[(1,)]
    assert sql("SELECT count(*) FROM payments.payments")==[(1,)]
    assert sql("SELECT allocation_strategy,status FROM inventory.stock_reservations")==[("SMARTSTOCK","confirmed")]
    assert sum(x[2] for x in before)-sum(x[2] for x in stock())==12
    paid=stock()
    click("Retour au catalogue")
    click("Douchette pluie")
    page.locator('[name=quantity]').fill("8")
    click("Vérifier la disponibilité")
    click("Ajouter au panier")
    click("Confirmer la commande")
    expect(page.get_by_text("Paiement refusé")).to_be_visible()
    expect(page.get_by_text("Expédition optimisée par SmartStock")).to_have_count(0)
    assert stock()==paid
    results["sagas"]=sql("""SELECT c.stage,r.status,r.allocation_strategy,r.warehouse_id
       FROM orders.checkout_requests c JOIN inventory.stock_reservations r ON r.id=c.reservation_id ORDER BY c.order_id""")
    results["events"]=sql("""SELECT order_id,count(distinct correlation_id),array_agg(event_type ORDER BY event_type)
        FROM (SELECT (payload->>'order_id')::int order_id, event_type, correlation_id FROM orders.outbox
          UNION ALL SELECT (payload->>'order_id')::int,event_type,correlation_id FROM inventory.outbox
          UNION ALL SELECT (payload->>'order_id')::int,event_type,correlation_id FROM payments.outbox) e
        WHERE order_id IS NOT NULL GROUP BY order_id ORDER BY order_id""")
    assert [r[1] for r in results["events"]]==[1,1]
    assert not errors,errors
    results.update(browser=browser.version,unchanged_after_estimate=True,replay=True,compensation=True,
                   analyst_checkout=403,shop_admin_api=403,anonymous=401,
                   price_mismatch=409,customer_override=422,empty_and_error_ui=True,
                   strategy_switch=True,mobile_width=390)
    page.close()


if __name__=="__main__":
    port=int(os.getenv("SS_TEST_PORT") or free_port())
    results["origin"]=f"http://127.0.0.1:{port}"
    passwords={r:secrets.token_urlsafe(24) for r in ROLES}
    with sandbox(passwords,port) as (app,platform):
        server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,access_log=False))
        thread=Thread(target=server.run,daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:break
                time.sleep(.1)
            with sync_playwright() as pw:
                with pw.chromium.launch(channel=os.getenv("SS_BROWSER","chrome") or None,headless=True) as browser:
                    exercise(browser,port,passwords,platform)
        finally:
            server.should_exit=True
            thread.join(10)
    (ROOT/"docs/preuves/validation/smartstock_ui.json").write_text(json.dumps(results,indent=2)+"\n")
    print("SmartStock browser checks passed")
