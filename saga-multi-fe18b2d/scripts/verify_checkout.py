import json, secrets, subprocess, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
sys.path.insert(0,str(Path.cwd()/"data"))
from events import check_event, TOPICS

URL="http://127.0.0.1:15180/"

def login(page, admin=None):
    page.goto(URL+"#boutique")
    def click(text):
        page.get_by_role("button",name=text,exact=True).first.click()
    click("Se connecter")
    if admin:
        fields=dict(username="admin",password=admin)
    else:
        click("Créer un compte")
        user="demo-"+secrets.token_hex(4)
        password=secrets.token_hex(16)
        fields=dict(username=user,email=user+"@example.invalid",password=password,confirmation=password)
    for k,v in fields.items():
        page.locator(f'.login-form [name={k}]').fill(v)
    click("Connexion" if admin else "Créer mon compte")
    page.get_by_role("button",name="Mon compte",exact=True).first.wait_for()
    if admin:
        page.goto(URL+"#orders")


def show(password):
    import ctypes
    time.sleep(2)
    width=ctypes.windll.user32.GetSystemMetrics(0)//2
    height=ctypes.windll.user32.GetSystemMetrics(1)-50
    with sync_playwright() as pw:
        windows=[]
        for x,credential in [(0,None),(width,password)]:
            browser=pw.chromium.launch(channel="chrome",headless=False,args=[
                f"--window-size={width},{height}",f"--window-position={x},0","--disable-session-crashed-bubble"])
            windows.append(browser)
            page=browser.new_page(no_viewport=True,locale="fr-FR")
            login(page,credential)
        print("Boutique et administration ouvertes",flush=True)
        while any(b.is_connected() and any(c.pages for c in b.contexts) for b in windows):
            time.sleep(.5)
            for browser in windows:
                try:
                    for context in browser.contexts:
                        if context.pages:
                            context.pages[0].wait_for_timeout(100)
                except Exception:
                    pass


def exercise(dc,admin_password):
    if not __debug__: raise RuntimeError("Assertions required")
    time.sleep(2)
    out=Path('docs/preuves-paiement')
    out.mkdir(exist_ok=True)
    stats={}
    def call(*args,code=None):
        return subprocess.check_output([*dc,*args],input=code.encode() if code else None,stderr=subprocess.PIPE).decode()
    def sql(stmt):
        return call("exec","-T","postgres","psql","-X","-At","-U","aquasave","-d","aquasave","-v","ON_ERROR_STOP=1",code=stmt).strip()
    def stock(label):
        values=list(map(int,sql("SELECT sum(quantity),sum(reserved_quantity),sum(quantity-reserved_quantity) FROM inventory.stock;").split('|')))
        stats[label]=values
        return values
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome",headless=True) as browser:
        page=browser.new_page(viewport={"width":1440,"height":960},locale="fr-FR")
        page.set_default_timeout(12000)
        stats["chrome"]=browser.version
        def button(name):return page.get_by_role("button",name=name,exact=True).first
        def click(name):button(name).click()
        def shot(name):
            page.wait_for_timeout(130)
            page.screenshot(path=str(out/(name+".png")))
        payloads=[]
        page.on("request", lambda r:payloads.append(r.post_data or '') if '/v1/orders' in r.url else None)
        page.on("response", lambda r:print(r.url.split("?")[0].split("/")[-1],r.status) if "/v1/" in r.url else None)
        admin=browser.new_page(viewport={"width":1500,"height":1080},locale="fr-FR")
        admin.set_default_timeout(16000)
        login(admin,admin_password)
        login(page)
        before=stock("initial")
        add=page.locator(".add-item")
        page.locator(".product-name").filter(has_text="100 litres").first.click()
        page.get_by_text("Plus que 5 disponibles",exact=True).wait_for()
        shot("disponibilite")
        # A controlled adjustment on this disposable database tests re-reading an open product.
        sql("UPDATE inventory.stock SET reserved_quantity=5 WHERE product_id=1017")
        page.get_by_text("Rupture de stock",exact=True).wait_for()
        sql("UPDATE inventory.stock SET reserved_quantity=0 WHERE product_id=1017")
        page.get_by_text("Plus que 5 disponibles",exact=True).wait_for()
        stats["stock_refresh"]=True
        page.keyboard.press("Escape")
        page.evaluate("window.scrollTo(0,0)")
        for index,n in [(0,1),(1,2),(2,3),(0,3)]:
            add.nth(index).click()
            expect(page.locator(".basket-item")).to_have_count(n)
        assert page.locator(".units span").all_text_contents()==["× 2","× 1","× 1"]
        shot("panier")
        with page.expect_response(lambda r:r.url.endswith("/v1/orders") and r.request.method=="POST") as posted:
            click("Passer la commande")
        result=posted.value.json()
        stats["sent"]=posted.value.request.post_data_json["items"]
        assert len(stats["sent"])==len(result["items"])==3
        assert [x["quantity"] for x in stats["sent"]]==[2,1,1]
        assert not result.get("reservation_id") and not result.get("allocation_strategy")
        assert all(not any(k in line for k in ("warehouse_id","reservation_id","allocation_strategy")) for line in result["items"])
        assert result["total_cents"]==5260
        stats["cart"]=result["items"]
        assert sum(l["line_total_cents"] for l in result["items"])==result["total_cents"]
        stats["total"]=result["total_cents"]
        assert sql("SELECT count(*) FROM orders.order_items WHERE order_id=1")=="3"
        button("Choisir mon mode de paiement").wait_for()
        expect(page.locator(".receipt .order-line")).to_have_count(3)
        assert stock("reserved")==[before[0],before[1]+4,before[2]-4]
        expect(admin.locator(".admin-items article")).to_have_count(3,timeout=14000)
        admin.locator(".saga-admin").screenshot(path=str(out/"admin-reservations.png"))
        page.locator(".delivery").screenshot(path=str(out/"livraison.png"))
        shot("attente")
        click("Choisir mon mode de paiement")
        shot("carte")
        def pay():
            page.locator('.demo-card input[type=password]').fill('731')
            click("Payer maintenant")
            expect(page.locator(".processing")).to_be_visible()
            assert not page.locator('.demo-card input').count()
        start=time.monotonic()
        pay()
        page.get_by_text("Traitement du paiement…",exact=True).wait_for()
        shot("traitement")
        button("Annuler la commande").wait_for()
        stats["elapsed_ms"]=round((time.monotonic()-start)*1000)
        assert stats["elapsed_ms"]>=1500
        assert stock("paid")==[before[0]-4,before[1],before[2]-4]
        assert int(sql("SELECT amount_cents FROM payments.payments WHERE order_id=1"))==stats["total"]
        shot("payee")
        admin.locator(".event-log").get_by_text("Commande payée",exact=True).wait_for()
        admin.locator(".saga-admin").screenshot(path=str(out/"admin-paiement.png"))
        click("Annuler la commande")
        click("Confirmer l’annulation")
        page.locator(".processing").filter(has_text="Restauration").wait_for()
        shot("compensation")
        page.locator(".receipt-action").get_by_text("Commande annulée",exact=False).wait_for()
        assert stock("cancelled")==before
        shot("annulee")
        admin.locator(".event-log").get_by_text("Commande annulée",exact=True).wait_for()
        expect(admin.locator(".event-log li").filter(has_text="Stock restauré")).to_have_count(3)
        size=admin.locator(".event-log li").count()
        page.wait_for_timeout(2400)
        assert size==admin.locator(".event-log li").count()
        stats["timeline_count"]=size
        admin.locator(".saga-admin").screenshot(path=str(out/"admin-restauration.png"))
        page.set_viewport_size({"width":390,"height":844})
        page.locator(".receipt").screenshot(path=str(out/"commande-mobile.png"))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.set_viewport_size({"width":390,"height":844})
        page.get_by_text("Retour au catalogue",exact=True).first.click()
        add.first.click()
        expect(page.locator(".basket")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        shot("panier-mobile")
        click("Passer la commande")
        click("Choisir mon mode de paiement")
        page.locator(".demo-card select").select_option("declined")
        page.locator(".demo-card").scroll_into_view_if_needed()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        shot("carte-mobile")
        pay()
        page.locator(".receipt-action").get_by_text("Paiement refusé",exact=False).wait_for()
        assert stock("released")==before
        shot("refus-mobile")
        # A third sale, then a real failure after refund. Restart Orders before retrying.
        page.set_viewport_size({"width":1440,"height":960})
        page.get_by_text("Retour au catalogue",exact=True).first.click()
        for i in range(3):add.nth(i).click()
        click("Passer la commande")
        click("Choisir mon mode de paiement")
        pay()
        click("Annuler la commande")
        call("stop","inventory")
        try:
            with page.expect_response(lambda r:r.url.endswith("/cancel") and r.status==503,timeout=30000):
                click("Confirmer l’annulation")
            button("Reprendre l’annulation").wait_for()
            assert sql("SELECT stage FROM orders.checkout_requests ORDER BY order_id DESC LIMIT 1")=="stock_restoration_processing"
            assert stock("interrupted")[0]==before[0]-3
            admin.locator(".saga-admin [role=alert]").filter(has_text="503").wait_for()
            admin.locator(".saga-admin").screenshot(path=str(out/"admin-reprise.png"))
        finally:
            call("start","inventory")
        call("restart","orders")
        for _ in range(60):
            if all("healthy" in call("ps","--format","{{.Health}}",s) and "unhealthy" not in call("ps","--format","{{.Health}}",s)
                   for s in ("inventory","orders")): break
            time.sleep(1)
        time.sleep(3)
        click("Reprendre l’annulation")
        page.locator(".receipt-action").get_by_text("Commande annulée",exact=False).wait_for(timeout=20000)
        assert stock("resumed")==before
        admin.locator(".event-log").get_by_text("Commande annulée",exact=True).wait_for()
        assert sql("SELECT count(*) FROM payments.outbox WHERE event_type='payment_refunded'")=="2"
        stats["restart_after_503"]=True
        assert all(not any(k in body for k in ('"731"','cvv','4242','4000 0000','12/35')) for body in payloads)
    for _ in range(35):
        rows=sql(" UNION ALL ".join("SELECT event_id,event_type,correlation_id,published FROM "+s+".outbox" for s in ("inventory","payments","orders"))).splitlines()
        if all(r.endswith('|t') for r in rows):break
        time.sleep(1)
    assert rows and all(r.endswith('|t') for r in rows)
    records=json.loads(call("exec","-T","orders-relay","python","-",code="""
from confluent_kafka import Consumer,TopicPartition
import json
c=Consumer({'bootstrap.servers':'kafka:9092','group.id':'verify','enable.auto.commit':False})
ps=[TopicPartition(t,p,0) for t in ['orders.events','payments.events','inventory.events','logistics.events'] for p in c.list_topics(t,timeout=10).topics[t].partitions]
count=sum(c.get_watermark_offsets(p,timeout=10)[1] for p in ps)
c.assign(ps)
rows=[]
for _ in range(count):
 m=c.poll(10)
 assert m and not m.error()
 rows.append([m.topic(),m.partition(),m.offset(),m.timestamp()[1],m.key().decode(),m.value().decode()])
print(json.dumps(rows))
c.close()
"""))
    events=[(m[0],json.loads(m[-1])) for m in records]
    if "--spark" in sys.argv:
        import os
        base=os.environ["CART_SPARK_IMAGE"]
        result=subprocess.run(["docker","run","--rm","-i","-e","SPARK_MASTER=local[2]",
            "-v",str(Path("data").resolve())+":/app:ro","-w","/app",base,"python","-c",
            Path("scripts/stage_cart.py").read_text(encoding="utf8")],input=json.dumps(records).encode(),
            stdout=subprocess.PIPE,check=True)
        stats["delta"]=json.loads(result.stdout.splitlines()[-1])
    assert all(not check_event(e) and TOPICS[e["event_type"]]==topic for topic,e in events)
    stats["kafka_count"]=len(events)
    from events import event_errors
    stats["quarantine_candidates"]=sum(bool(event_errors(json.dumps(e))) for _,e in events)
    assert stats["quarantine_candidates"]==0
    created=next(e["payload"] for _,e in events if e["event_type"]=="order_created" and e["payload"]["order_id"]==1)
    assert len(created["items"])==3 and created["total_cents"]==stats["total"]
    assert not any("warehouse" in str(line) for line in created["items"])
    stats["kafka_order_created"]=created
    assert {r.split('|')[0] for r in rows}=={e['event_id'] for _,e in events}
    stats["events"]=[{"type":e["event_type"],"correlation":e["correlation_id"]} for _,e in events if e["payload"].get("order_id")]
    for name,value in [('db',call('exec','-T','postgres','pg_dump','-U','aquasave','--data-only','-n','orders','-n','payments','-n','inventory','aquasave')),
                       ('logs',call('logs','--no-color','orders','inventory','payments','gateway','orders-relay','payments-relay','inventory-relay')),('broker',json.dumps(events))]:
        assert not any(term in value.lower().replace(" ","") for term in ('4242424242424242','4000000000000002','"cvv"','"731"','cvv=731'))
        stats[name+"_card_markers"]=False
    (out/"resultats.json").write_text(json.dumps(stats,indent=2),encoding="utf8")
    print("Chrome and Kafka OK",flush=True)
