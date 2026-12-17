import json, secrets, subprocess, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
sys.path.insert(0,str(Path.cwd()/"data"))
from events import check_event, TOPICS

def exercise(dc):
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
        page.goto("http://127.0.0.1:15179/#boutique")
        click("Se connecter")
        click("Créer un compte")
        user="demo-"+secrets.token_hex(4)
        password=secrets.token_hex(16)
        for k,v in dict(username=user,email=user+"@example.invalid",password=password,confirmation=password).items():
            page.locator(f'.login-form [name={k}]').fill(v)
        click("Créer mon compte")
        button("Mon compte").wait_for()
        before=stock("initial")
        add=page.locator(".add-item")
        add.first.click()
        add.first.click()
        add.nth(1).click()
        expect(page.locator(".basket-item")).to_have_count(2)
        shot("panier")
        page.locator(".units button").first.click()
        click("Passer la commande")
        button("Choisir mon mode de paiement").wait_for()
        assert stock("reserved")==[before[0],before[1]+2,before[2]-2]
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
        assert stock("paid")==[before[0]-2,before[1],before[2]-2]
        shot("payee")
        click("Annuler la commande")
        click("Confirmer l’annulation")
        page.locator(".processing").filter(has_text="Restauration").wait_for()
        shot("compensation")
        page.locator(".receipt-action").get_by_text("Commande annulée",exact=False).wait_for()
        assert stock("cancelled")==before
        shot("annulee")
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
        add.first.click()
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
            assert stock("interrupted")[0]==before[0]-1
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
        assert sql("SELECT count(*) FROM payments.outbox WHERE event_type='payment_refunded'")=="2"
        stats["restart_after_503"]=True
        assert all(not any(k in body for k in ('"731"','cvv','4242','4000 0000','12/35')) for body in payloads)
    for _ in range(35):
        rows=sql(" UNION ALL ".join("SELECT event_id,event_type,correlation_id,published FROM "+s+".outbox" for s in ("inventory","payments","orders"))).splitlines()
        if all(r.endswith('|t') for r in rows):break
        time.sleep(1)
    assert rows and all(r.endswith('|t') for r in rows)
    events=json.loads(call("exec","-T","orders-relay","python","-",code="""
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
 rows.append([m.topic(),json.loads(m.value())])
print(json.dumps(rows))
c.close()
"""))
    assert all(not check_event(e) and TOPICS[e["event_type"]]==topic for topic,e in events)
    stats["kafka_count"]=len(events)
    assert {r.split('|')[0] for r in rows}=={e['event_id'] for _,e in events}
    stats["events"]=[{"type":e["event_type"],"correlation":e["correlation_id"]} for _,e in events if e["payload"].get("order_id")]
    for name,value in [('db',call('exec','-T','postgres','pg_dump','-U','aquasave','--data-only','-n','orders','-n','payments','-n','inventory','aquasave')),
                       ('logs',call('logs','--no-color','orders','inventory','payments','gateway','orders-relay','payments-relay','inventory-relay')),('broker',json.dumps(events))]:
        assert not any(term in value.lower().replace(" ","") for term in ('4242424242424242','4000000000000002','"cvv"','"731"','cvv=731'))
        stats[name+"_card_markers"]=False
    (out/"resultats.json").write_text(json.dumps(stats,indent=2),encoding="utf8")
    print("Chrome and Kafka OK",flush=True)
