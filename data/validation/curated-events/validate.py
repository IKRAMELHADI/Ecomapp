"""Zone curated des événements Kafka : tables métier et quarantaine exactes, bilan sans perte, ventes par jour égales
au KPI temps réel une fois retirées les confirmations écartées, ventes par jour et catégorie égales à un recalcul
depuis Kafka et le fichier du catalogue, second lancement identique au premier.

Lancer depuis la racine du dépôt : python data/validation/curated-events/validate.py
Prérequis : Docker Desktop, LAKE_INGEST_SECRET, LAKE_STAGING_SECRET, LAKE_STREAMING_SECRET, LAKE_CURATED_SECRET et
LAKE_ANALYST_SECRET dans l'environnement ou dans .env, Kafka (topics créés) et MinIO (comptes créés) démarrés :
docker start market-kafka market-minio
La chaîne raw, staging et KPI tourne sur des tables, des checkpoints et des offsets de départ propres au run ; les
tables sont relues avec le compte analyst, qui lit curated et consumption sans pouvoir y écrire.
Pas d'événement en retard : le KPI temps réel les écarte au-delà de son watermark alors que staging et curated les
gardent, ce qui fausserait la comparaison ; leur traitement est couvert par data/validation/raw-staging.
"""
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"

PREFIX = f"preuve-curated-events/{STAMP}"
RAW = f"s3a://raw/{PREFIX}/kafka_events"
EVENTS = f"s3a://staging/{PREFIX}/events"
QUARANTINE = f"s3a://staging/{PREFIX}/quarantine_events"
KPI = f"s3a://consumption/{PREFIX}/orders_per_minute"
CURATED = f"s3a://curated/{PREFIX}"
DAILY = f"s3a://consumption/{PREFIX}/sales_daily"
CATEGORY = f"s3a://consumption/{PREFIX}/sales_daily_category"
CHECKPOINTS = f"s3a://checkpoints/{PREFIX}"
TOPICS = ["catalog.events", "inventory.events", "logistics.events", "orders.events", "payments.events", "web.events"]
NETWORK = ["--network", "ecomapp_default"]
PRODUCER_SERVICE = "spark-orders"

ORDERS = {"count": 2000, "rate": 40, "seed": 41, "duplicates": 0.05, "replays": 0.05, "invalid": 0.02, "incoherent": 0.05}
STOCK = {"count": 400, "rate": 20, "seed": 42, "duplicates": 0.05}
WAREHOUSES = {"count": 300, "rate": 20, "seed": 43, "duplicates": 0.05}
CATCH_UP_TIMEOUT = 600
CURATE = {"STAGING_EVENTS_TABLE": EVENTS, "CURATED_EVENTS_ROOT": CURATED, "SALES_DAILY_TABLE": DAILY,
          "SALES_DAILY_CATEGORY_TABLE": CATEGORY}
TABLES = ["orders", "order_items", "payments", "stock_movements", "warehouse_states", "quarantine", "products"]

# Cas que les producteurs ne font pas : stock au-delà de la capacité, mouvement sans entrepôt, des clics, hors du
# périmètre de la zone curated, et deux commandes confirmées pour le KPI par catégorie : l'une sur deux catégories,
# l'autre avec un produit absent du catalogue.
EXTRAS = """
import json
from datetime import datetime, timezone
from confluent_kafka import Producer
from events import TOPICS, make_event, to_bytes
from load_catalog import SOURCE_FILE
now = datetime.now(timezone.utc)
catalog = json.loads(SOURCE_FILE.read_text(encoding="utf-8"))["products"]
one = catalog[0]
two = next(p for p in catalog if p["category"] != one["category"])
missing = max(p["product_id"] for p in catalog) + 1000
base = int(now.timestamp() * 1000) * 10


def confirmed_order(order_id, lines):
    items = [{"product_id": p, "warehouse_id": 1, "quantity": q, "unit_price_cents": c} for p, q, c in lines]
    total = sum(q * c for _, q, c in lines)
    created = make_event("order_created", order_id, {"order_id": order_id, "customer_id": 7, "currency": "EUR",
                                                     "items": items, "total_cents": total}, event_time=now)
    paid = make_event("order_confirmed", order_id, {"order_id": order_id, "status": "paid", "total_cents": total,
                                                    "currency": "EUR"},
                      correlation_id=created["correlation_id"], event_time=now)
    return [created, paid]


events = [make_event("warehouse_stock_updated", w, {"warehouse_id": w, "stock_quantity": s, "capacity_units": 1000},
                     event_time=now) for w, s in ((91, 1001), (92, 1200), (93, 1000))]
events += [make_event("stock_reserved", f"100{i}-x", {"product_id": 1000 + i, "quantity": 1, "available_quantity": 5},
                      event_time=now) for i in (1, 2)]
events += [make_event("product_clicked", f"s{i}", {"session_id": f"s{i}", "product_id": 1001}, event_time=now)
           for i in range(5)]
events += confirmed_order(base + 1, [(one["product_id"], 2, one["price_cents"]),
                                     (two["product_id"], 1, two["price_cents"])])
events += confirmed_order(base + 2, [(missing, 2, 500)])
p = Producer({"bootstrap.servers": "kafka:9092", "enable.idempotence": True, "acks": "all"})
for e in events:
    p.produce(TOPICS[e["event_type"]], key=e["aggregate_id"], value=to_bytes(e))
print(p.flush(30), len(events))
print(json.dumps({"deux_categories": {"order_id": str(base + 1), "categories": [one["category"], two["category"]],
                                      "total_cents": 2 * one["price_cents"] + two["price_cents"]},
                  "hors_catalogue": {"order_id": str(base + 2), "product_id": str(missing), "quantity": 2,
                                     "total_cents": 1000}}))
"""

# Référence indépendante du job : relecture de Kafka sur la plage exacte, règle de staging (event_errors), doublons
# retirés, puis règles métier réécrites en Python. Le catalogue est relu dans son fichier, pas dans le lake.
ORACLE = """
import json, sys
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from confluent_kafka import Consumer, TopicPartition
from events import event_errors, from_bytes
from load_catalog import SOURCE_FILE
start, end = json.loads(sys.argv[1]), json.loads(sys.argv[2])
catalog = json.loads(SOURCE_FILE.read_text(encoding="utf-8"))["products"]
category = {str(p["product_id"]): p["category"] for p in catalog}
consumer = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "preuve-curated", "enable.auto.commit": False})
consumer.assign([TopicPartition(t, int(p), o) for t, parts in start.items() for p, o in parts.items()])
todo = sum(end[t][p] - start[t][p] for t in start for p in start[t])
read, rejected, seen, events = 0, 0, set(), []
while read < todo:
    msg = consumer.poll(10)
    if msg is None:
        break
    if msg.error() or msg.offset() >= end[msg.topic()][str(msg.partition())]:
        continue
    read += 1
    if event_errors(msg.value()):
        rejected += 1
        continue
    event = from_bytes(msg.value())
    if event["event_id"] not in seen:
        seen.add(event["event_id"])
        events.append(event)
consumer.close()

ORDER_TYPES = ("order_created", "order_confirmed", "order_failed")
PAYMENT_TYPES = ("payment_succeeded", "payment_failed")
MOVEMENTS = ("stock_reserved", "stock_released", "stock_confirmed", "stock_adjusted")


def text(value):
    return None if value is None else str(value)


def absent(p, fields):
    return next((f"champ obligatoire absent : {f}" for f in fields if p.get(f) is None), None)


def when(e):
    return (e["event_time"], e["event_id"])


def by_category(orders, sold=("confirmee",)):
    cells = defaultdict(lambda: {"orders": set(), "quantity": 0, "revenue_cents": 0})
    for oid, o in orders.items():
        if o["status"] not in sold:
            continue
        for i in o["items"]:
            cell = cells[(o["outcome_at"][:10], category.get(str(i["product_id"]), "unknown"), o["currency"])]
            cell["orders"].add(oid)
            cell["quantity"] += i["quantity"]
            cell["revenue_cents"] += i["quantity"] * i["unit_price_cents"]
    return [{"sales_date": day, "category": name, "currency": currency, "orders": len(c["orders"]),
             "quantity": c["quantity"], "revenue_cents": c["revenue_cents"]}
            for (day, name, currency), c in sorted(cells.items())]


def reference(count_replays=False, lines_rule=True):
    quarantine, groups = {}, defaultdict(list)
    for e in events:
        if e["event_type"] not in ORDER_TYPES:
            continue
        p = e["payload"]
        motif = absent(p, ("order_id", "total_cents", "currency"))
        if not motif and e["event_type"] == "order_created" and not p.get("items"):
            motif = "champ obligatoire absent : items"
        if motif:
            quarantine[e["event_id"]] = (e["event_type"], e["aggregate_id"], motif)
        else:
            groups[text(p["order_id"])].append(e)
    orders, known, confirmations = {}, set(), {}
    for oid, evs in groups.items():
        created = sorted((e for e in evs if e["event_type"] == "order_created"), key=when)
        outs = sorted((e for e in evs if e["event_type"] != "order_created"), key=when)
        motif = None
        if not created:
            motif = "issue sans création"
        else:
            known.add(oid)
            c = created[0]["payload"]
            lines = sum(i["quantity"] * i["unit_price_cents"] for i in c["items"])
            if lines_rule and lines != c["total_cents"]:
                motif = "somme des lignes différente du total"
            elif len({e["event_type"] for e in outs}) > 1:
                motif = "issues contradictoires"
            elif outs and outs[0]["payload"]["total_cents"] != c["total_cents"]:
                motif = "montant de l'issue différent de la création"
        if motif:
            for e in evs:
                quarantine[e["event_id"]] = (e["event_type"], e["aggregate_id"], motif)
            continue
        first = outs[0] if outs else None
        kind, status = (first["event_type"], first["payload"].get("status")) if first else (None, None)
        orders[oid] = {"order_id": oid, "customer_id": text(c.get("customer_id")), "currency": c["currency"],
                       "total_cents": c["total_cents"], "items_count": len(c["items"]),
                       "created_at": created[0]["event_time"],
                       "status": "confirmee" if kind == "order_confirmed" else "paiement_refuse"
                       if status == "payment_failed" else "echouee" if kind == "order_failed" else "en_attente",
                       "outcome_at": first["event_time"] if first else None, "outcome_status": status,
                       "reason": first["payload"].get("reason") if first else None, "payment_id": None,
                       "payment_status": None, "source_events": len(evs), "items": c["items"]}
        confirmations[oid] = sum(e["event_type"] == "order_confirmed" for e in outs)

    payments, pgroups = {}, defaultdict(list)
    for e in events:
        if e["event_type"] not in PAYMENT_TYPES:
            continue
        p = e["payload"]
        motif = absent(p, ("payment_id", "order_id", "amount_cents"))
        if motif:
            quarantine[e["event_id"]] = (e["event_type"], e["aggregate_id"], motif)
        else:
            pgroups[text(p["payment_id"])].append(e)
    for pid, evs in pgroups.items():
        first = sorted(evs, key=when)[0]
        p, oid = first["payload"], text(first["payload"]["order_id"])
        motif = ("paiement sans commande" if oid not in known else "commande en quarantaine" if oid not in orders
                 else "montant du paiement différent de la commande" if p["amount_cents"] != orders[oid]["total_cents"]
                 else None)
        if motif:
            for e in evs:
                quarantine[e["event_id"]] = (e["event_type"], e["aggregate_id"], motif)
            continue
        payments[pid] = {"payment_id": pid, "order_id": oid, "amount_cents": p["amount_cents"],
                         "currency": p.get("currency"), "status": p.get("status"), "reason": p.get("reason"),
                         "event_type": first["event_type"], "paid_at": first["event_time"], "source_events": len(evs)}
    for oid in orders:
        mine = [pay for pay in payments.values() if pay["order_id"] == oid]
        if mine:
            last = max(mine, key=lambda pay: (pay["paid_at"], pay["payment_id"]))
            orders[oid]["payment_id"], orders[oid]["payment_status"] = last["payment_id"], last["status"]

    stock, warehouses = {}, {}
    for e in events:
        p = e["payload"]
        if e["event_type"] in MOVEMENTS:
            motif = absent(p, ("product_id", "warehouse_id", "available_quantity"))
            if motif:
                quarantine[e["event_id"]] = (e["event_type"], e["aggregate_id"], motif)
            else:
                stock[e["event_id"]] = {"event_id": e["event_id"], "event_type": e["event_type"],
                                        "event_time": e["event_time"], "product_id": text(p["product_id"]),
                                        "warehouse_id": text(p["warehouse_id"]),
                                        "available_quantity": p["available_quantity"], "quantity": p.get("quantity"),
                                        "reservation_id": text(p.get("reservation_id")),
                                        "order_id": text(p.get("order_id")), "correlation_id": e["correlation_id"]}
        elif e["event_type"] == "warehouse_stock_updated":
            motif = absent(p, ("warehouse_id", "stock_quantity", "capacity_units"))
            if not motif and p["stock_quantity"] > p["capacity_units"]:
                motif = "stock au-delà de la capacité"
            if motif:
                quarantine[e["event_id"]] = (e["event_type"], e["aggregate_id"], motif)
            else:
                warehouses[e["event_id"]] = {"event_id": e["event_id"], "event_time": e["event_time"],
                                             "warehouse_id": text(p["warehouse_id"]),
                                             "stock_quantity": p["stock_quantity"],
                                             "capacity_units": p["capacity_units"],
                                             "fill_pct": -(-p["stock_quantity"] * 100 // p["capacity_units"])}

    daily = defaultdict(lambda: {"orders": 0, "revenue_cents": 0, "failed_orders": 0})
    for oid, o in orders.items():
        if o["status"] == "confirmee":
            times = confirmations[oid] if count_replays else 1
            d = daily[(o["outcome_at"][:10], o["currency"])]
            d["orders"] += times
            d["revenue_cents"] += times * o["total_cents"]
        elif o["status"] in ("paiement_refuse", "echouee"):
            daily[(o["outcome_at"][:10], o["currency"])]["failed_orders"] += 1
    sales = []
    for (day, currency), d in sorted(daily.items()):
        n, failed = d["orders"], d["failed_orders"]
        pct = Decimal(repr(100 * failed / (n + failed))).quantize(Decimal("0.1"), ROUND_HALF_UP)
        sales.append({"sales_date": day, "currency": currency, "orders": n, "revenue_cents": d["revenue_cents"],
                      "failed_orders": failed, "average_basket_cents": (2 * d["revenue_cents"] + n) // (2 * n) if n else None,
                      "failed_pct": float(pct)})
    items = [{"order_id": oid, "line_no": n + 1, "product_id": text(i["product_id"]), "quantity": i["quantity"],
              "unit_price_cents": i["unit_price_cents"], "line_cents": i["quantity"] * i["unit_price_cents"],
              "created_at": o["created_at"]} for oid, o in orders.items() for n, i in enumerate(o["items"])]
    categories, with_refused = by_category(orders), by_category(orders, ("confirmee", "paiement_refuse", "echouee"))
    for o in orders.values():
        del o["items"]
    return {"orders": list(orders.values()), "order_items": items, "payments": list(payments.values()),
            "stock_movements": list(stock.values()), "warehouse_states": list(warehouses.values()),
            "quarantine": [{"event_id": k, "event_type": t, "aggregate_id": a, "motif": m}
                           for k, (t, a, m) in quarantine.items()],
            "sales_daily": sales, "sales_daily_category": categories, "contre_refusees": with_refused,
            "products": [{"product_id": str(p["product_id"]), "sku": p.get("sku"), "name": p["name"],
                          "category": p["category"], "price_cents": p["price_cents"], "currency": p["currency"],
                          "status": p["status"], "description": p.get("description"),
                          "attributes": json.dumps(p["attributes"], ensure_ascii=False, separators=(",", ":"))
                          if "attributes" in p else None} for p in catalog]}


# KPI temps réel : première confirmation valide en euros de chaque commande, au jour de son heure d'événement.
kpi, first = defaultdict(lambda: [0, 0]), {}
for e in sorted(events, key=when):
    p = e["payload"]
    if e["event_type"] == "order_confirmed" and p.get("order_id") is not None and p.get("currency") == "EUR":
        first.setdefault(p["order_id"], (e["event_time"][:10], p.get("total_cents") or 0))
for day, total in first.values():
    kpi[day][0] += 1
    kpi[day][1] += total

ref = reference()
groups = defaultdict(list)
for e in events:
    if e["event_type"] in ORDER_TYPES and e["payload"].get("order_id") is not None:
        groups[str(e["payload"]["order_id"])].append(e["event_type"])
print(json.dumps({
    "messages_attendus": todo, "messages_lus": read, "rejets_staging": rejected, "evenements_valides": len(events),
    "par_type": {t: sum(e["event_type"] == t for e in events) for t in sorted({e["event_type"] for e in events})},
    "reference": ref,
    "contre_republiees": reference(count_replays=True)["sales_daily"],
    "contre_sans_lignes": reference(lines_rule=False)["orders"],
    "kpi": {day: {"orders": n, "revenue_cents": r} for day, (n, r) in sorted(kpi.items())},
    "republiees": sorted(oid for oid, types in groups.items() if types.count("order_confirmed") >= 2),
    "contradictoires": sorted(oid for oid, types in groups.items()
                              if "order_confirmed" in types and "order_failed" in types),
}))
"""

READ_TABLES = """
import json, os, sys
from datetime import timezone
from deltalake import DeltaTable
opts = {"AWS_ENDPOINT_URL": "http://minio:9000", "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true"}
paths = json.loads(sys.argv[1])
LINEAGE = ("staging_run_ts", "curated_at")


def plain(value):
    if hasattr(value, "hour"):
        moment = value.astimezone(timezone.utc) if value.tzinfo else value
        return moment.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


out = {}
for name, uri in paths.items():
    dt = DeltaTable(uri, storage_options=opts)
    rows = dt.to_pyarrow_table().to_pylist()
    sizes = dt.get_add_actions(flatten=True).column("size_bytes").to_pylist()
    lineage = sorted({str(r.get("curated_at")) for r in rows}) if rows and "curated_at" in rows[0] else []
    keep = [{k: plain(v) for k, v in r.items() if k not in LINEAGE and k != "payload"} for r in rows]
    if name == "quarantine":
        for kept, r in zip(keep, rows):
            p = json.loads(r["payload"])
            kept["order_id"], kept["total_cents"] = p.get("order_id"), p.get("total_cents")
            kept["event_time"] = plain(r["event_time"])
    out[name] = {"version": dt.version(), "lignes": len(rows), "fichiers": len(sizes),
                 "taille_moyenne_ko": round(sum(sizes) / len(sizes) / 1024, 1) if sizes else None,
                 "curated_at": lineage, "rows": keep}
print(json.dumps(out))
"""

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())
SECRETS = [v for k, v in ENV.items() if v and k.startswith("LAKE_")]
ANALYST = ["-e", "MINIO_ACCESS_KEY=analyst", "-e", f"MINIO_SECRET_KEY={ENV.get('LAKE_ANALYST_SECRET', '')}"]
JOBS = {
    "raw": ("market-raw-curated-preuve", "ingest-raw", {"RAW_EVENTS_TABLE": RAW, "RAW_EVENTS_CHECKPOINT": f"{CHECKPOINTS}/raw"}),
    "staging": ("market-staging-curated-preuve", "stage-events", {
        "RAW_EVENTS_TABLE": RAW, "STAGING_EVENTS_TABLE": EVENTS, "QUARANTINE_EVENTS_TABLE": QUARANTINE,
        "STAGING_EVENTS_CHECKPOINT": f"{CHECKPOINTS}/staging"}),
    "kpi": ("market-kpi-curated-preuve", "spark-orders", {
        "ORDERS_PER_MINUTE_TABLE": KPI, "ORDERS_PER_MINUTE_CHECKPOINT": f"{CHECKPOINTS}/kpi"}),
}
STEPS = []


def redact(text):
    for secret in SECRETS:
        text = text.replace(secret, "<secret masqué>")
    return text


def run(key, cmd, check=True):
    p = subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    shown = redact(" ".join(c if len(c) < 200 else "<script python>" for c in cmd))
    (RUN / f"{len(STEPS) + 1:02d}-{key}.log").write_text(
        f"Commande : {shown}\nCode : {p.returncode}\nSTDOUT :\n{redact(p.stdout)}\nSTDERR :\n{redact(p.stderr)}", encoding="utf-8"
    )
    STEPS.append({"etape": key, "code": p.returncode})
    print(f"{key} : code {p.returncode}", flush=True)
    if check and p.returncode != 0:
        raise SystemExit(f"{key} en échec, voir {RUN}")
    return p.stdout


def quiet(cmd):
    return subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def last_json(text):
    return json.loads([line for line in text.splitlines() if line.startswith("{")][-1])


def running(name):
    return quiet(["docker", "inspect", "-f", "{{.State.Running}}", name]).strip() == "true"


def offsets():
    out = quiet(["docker", "exec", "market-kafka", "/opt/kafka/bin/kafka-get-offsets.sh", "--bootstrap-server", "localhost:9092"])
    found = {t: {} for t in TOPICS}
    for line in out.split():
        topic, partition, offset = line.rsplit(":", 2)
        if topic in found:
            found[topic][partition] = int(offset)
    return found


def total(found, topic=None):
    return sum(o for t, parts in found.items() if topic in (None, t) for o in parts.values())


def batches(log, prefix="batch="):
    # Un lot rejoué après un redémarrage est journalisé deux fois : on garde sa dernière ligne.
    return {f["batch"]: f for f in (dict(part.split("=", 1) for part in line.split() if "=" in part)
                                    for line in log.splitlines() if line.startswith(prefix))}


def caught_up(start, end):
    raw = batches(quiet(["docker", "logs", JOBS["raw"][0]]))
    kpi = batches(quiet(["docker", "logs", JOBS["kpi"][0]]))
    staged = sum(int(b["lus"]) for b in batches(quiet(["docker", "logs", JOBS["staging"][0]]), "staging batch=").values())
    return (max((int(b["offsets"]) for b in raw.values()), default=0) == total(end)
            and max((int(b["offsets"]) for b in kpi.values()), default=0) == total(end, "orders.events")
            and staged >= total(end) - total(start))


def produce(key, script, params, *flags):
    args = [f"--{k}={v}" for k, v in params.items()]
    return run(key, ["docker", "compose", "run", "--rm", "--no-deps", "-v", f"{RUN.as_posix()}:/out", PRODUCER_SERVICE, "python",
                     script, *flags, *args])


def curate(key):
    env = [x for k, v in CURATE.items() for x in ("-e", f"{k}={v}")]
    started = time.monotonic()
    log = run(key, ["docker", "compose", "run", "--rm", "--no-deps", *env, "curate-events"], check=False)
    return log, time.monotonic() - started, STEPS[-1]["code"]


def read_tables(key):
    paths = {name: f"s3://{CURATED.removeprefix('s3a://')}/{name}" for name in TABLES}
    paths["sales_daily"] = DAILY.replace("s3a://", "s3://")
    paths["sales_daily_category"] = CATEGORY.replace("s3a://", "s3://")
    paths["kpi"] = KPI.replace("s3a://", "s3://")
    return last_json(run(key, ["docker", "run", "--rm", *NETWORK, *ANALYST, "market-dashboard-api", "python", "-c",
                               READ_TABLES, json.dumps(paths)]))


def keyed(rows, key):
    return {tuple(r[k] for k in key) if isinstance(key, tuple) else r[key]: r for r in rows}


def compare(expected, found, key):
    exp, got = keyed(expected, key), keyed(found, key)
    fields = list(expected[0]) if expected else []
    diff = [k for k in exp.keys() & got.keys() if any(exp[k][f] != got[k].get(f) for f in fields)]
    return {"attendues": len(exp), "trouvees": len(got), "absentes": len(exp.keys() - got.keys()),
            "en_trop": len(got.keys() - exp.keys()), "differentes": len(diff),
            "exemple_difference": {"attendu": exp[diff[0]], "trouve": got[diff[0]]} if diff else None}


def kpi_by_day(rows):
    # Table en ajout : la dernière valeur d'une fenêtre est la plus grande.
    windows = {}
    for r in rows:
        w = windows.setdefault(r["window_start"], [0, 0])
        w[0], w[1] = max(w[0], r["orders"]), max(w[1], r["revenue_cents"])
    days = {}
    for start, (n, revenue) in windows.items():
        d = days.setdefault(start[:10], {"orders": 0, "revenue_cents": 0})
        d["orders"] += n
        d["revenue_cents"] += revenue
    return dict(sorted(days.items()))


def main():
    missing = [k for k in ("LAKE_INGEST_SECRET", "LAKE_STAGING_SECRET", "LAKE_STREAMING_SECRET", "LAKE_CURATED_SECRET",
                           "LAKE_ANALYST_SECRET") if not ENV.get(k)]
    if missing:
        raise SystemExit(f"variables absentes : {', '.join(missing)}")
    for name in ("market-kafka", "market-minio"):
        if not running(name):
            raise SystemExit(f"{name} n'est pas démarré : docker start market-kafka market-minio")
    RUN.mkdir(parents=True, exist_ok=False)
    quiet(["docker", "rm", "-f", *(name for name, _, _ in JOBS.values())])

    run("build", ["docker", "compose", "build", "ingest-raw", "dashboard-api"])
    # Le catalogue est une donnée de référence, pas une table du run : déposé une fois, puis contrôlé en staging.
    run("catalogue-raw", ["docker", "compose", "run", "--rm", "--no-deps", "load-catalog"])
    run("catalogue-staging", ["docker", "compose", "run", "--rm", "--no-deps", "stage-catalog"])
    start = offsets()
    JOBS["raw"][2]["RAW_EVENTS_STARTING_OFFSETS"] = json.dumps(start)
    JOBS["kpi"][2]["ORDERS_STARTING_OFFSETS"] = json.dumps({"orders.events": start["orders.events"]})
    for key, (name, service, env) in JOBS.items():
        run(f"job-{key}", ["docker", "compose", "run", "-d", "--no-deps", "--name", name,
                           *[x for k, v in env.items() for x in ("-e", f"{k}={v}")], service])
    # Le staging attend que la table raw existe, donc les premiers messages : on n'attend que raw et le KPI.
    deadline = time.monotonic() + 240
    while not all("query started" in quiet(["docker", "logs", JOBS[key][0]]) for key in ("raw", "kpi")):
        if time.monotonic() > deadline:
            raise SystemExit("les jobs de la chaîne n'ont pas démarré")
        time.sleep(3)

    sent_started = time.monotonic()
    produce("producteur-commandes", "produce_orders.py", ORDERS, "--payments",
                         "--oracle=/out/producteur-commandes.json")
    produce("producteur-stock", "produce_stock.py", STOCK)
    produce("producteur-entrepots", "produce_stock.py", WAREHOUSES, "--warehouses")
    extras = last_json(run("cas-supplementaires", ["docker", "compose", "run", "--rm", "--no-deps", PRODUCER_SERVICE,
                                                   "python", "-c", EXTRAS]))
    sent_s = time.monotonic() - sent_started
    end = offsets()

    deadline, streak = time.monotonic() + CATCH_UP_TIMEOUT, 0
    while streak < 3 and time.monotonic() < deadline:
        streak = streak + 1 if caught_up(start, end) else 0
        time.sleep(2)
    chain_caught_up = streak >= 3
    for key, (name, _, _) in JOBS.items():
        run(f"arret-{key}", ["docker", "stop", name])
        run(f"logs-{key}", ["docker", "logs", name])
    quiet(["docker", "rm", "-f", *(name for name, _, _ in JOBS.values())])

    first_log, first_s, first_code = curate("curate-1")
    first = read_tables("tables-1")
    second_log, second_s, second_code = curate("curate-2")
    second = read_tables("tables-2")
    oracle = last_json(run("reference-kafka", ["docker", "compose", "run", "--rm", "--no-deps", PRODUCER_SERVICE, "python",
                                               "-c", ORACLE, json.dumps(start), json.dumps(end)]))
    producer = json.loads((RUN / "producteur-commandes.json").read_text(encoding="utf-8"))
    ref = oracle["reference"]

    keys = {"orders": "order_id", "order_items": ("order_id", "line_no"), "payments": "payment_id",
            "stock_movements": "event_id", "warehouse_states": "event_id", "quarantine": "event_id",
            "sales_daily": ("sales_date", "currency"), "products": "product_id",
            "sales_daily_category": ("sales_date", "category", "currency")}
    sources = {"products": "fichier du catalogue", "sales_daily_category": "référence Kafka et fichier du catalogue"}
    tables = {name: compare(ref[name], first[name]["rows"], key) for name, key in keys.items()}
    exact = {name: c["absentes"] == c["en_trop"] == c["differentes"] == 0 for name, c in tables.items()}
    repeat = all(compare(first[name]["rows"], second[name]["rows"], key)["differentes"] == 0
                 and first[name]["lignes"] == second[name]["lignes"] for name, key in keys.items())
    rewritten = all(second[name]["version"] == first[name]["version"] + 1 for name in keys)

    curated_lines = [line for line in first_log.splitlines() if line.startswith("curated ")]
    job_checks = [line for line in curated_lines if line.startswith(("curated OK", "curated ALERTE"))]
    kpi_table = kpi_by_day(first["kpi"]["rows"])
    daily_table = {r["sales_date"]: r for r in first["sales_daily"]["rows"] if r["currency"] == "EUR"}
    set_aside = {}
    for r in sorted(first["quarantine"]["rows"], key=lambda r: (r["event_time"], r["event_id"])):
        if r["event_type"] == "order_confirmed":
            set_aside.setdefault(str(r["order_id"]), (r["event_time"][:10], r["total_cents"]))
    explained = {}
    for day, revenue in set_aside.values():
        d = explained.setdefault(day, {"orders": 0, "revenue_cents": 0})
        d["orders"] += 1
        d["revenue_cents"] += revenue
    reconciled = {day: {"orders": daily_table.get(day, {}).get("orders", 0) + explained.get(day, {}).get("orders", 0),
                        "revenue_cents": daily_table.get(day, {}).get("revenue_cents", 0)
                        + explained.get(day, {}).get("revenue_cents", 0)}
                  for day in sorted(set(daily_table) | set(explained))}

    orders_table = keyed(first["orders"]["rows"], "order_id")
    ref_orders = keyed(ref["orders"], "order_id")
    quarantined = keyed(first["quarantine"]["rows"], "event_id")
    replayed = next(oid for oid in oracle["republiees"] if oid in ref_orders)
    contradictory = oracle["contradictoires"][0]
    confirmed = next(oid for oid, o in sorted(ref_orders.items()) if o["status"] == "confirmee" and oid != replayed
                     and o["payment_status"] == "succeeded")
    refused = next(oid for oid, o in sorted(ref_orders.items()) if o["status"] == "paiement_refuse")
    known = []
    for label, oid in (("confirmée", confirmed), ("refusée", refused), ("confirmation republiée", replayed)):
        o = orders_table.get(oid, {})
        known.append({"cas": label, "order_id": oid, "statut": o.get("status"), "total_cents": o.get("total_cents"),
                      "paiement": o.get("payment_status"), "evenements_fusionnes": o.get("source_events"),
                      "conforme": all(o.get(f) == v for f, v in ref_orders[oid].items())})
    contra_rows = [r for r in quarantined.values()
                   if r["event_type"].startswith("order_") and str(r["order_id"]) == contradictory]
    known.append({"cas": "issues contradictoires", "order_id": contradictory, "statut": "absente de orders"
                  if contradictory not in orders_table else "présente", "total_cents": None, "paiement": None,
                  "evenements_fusionnes": len(contra_rows),
                  "conforme": contradictory not in orders_table and bool(contra_rows)
                  and {r["motif"] for r in contra_rows} == {"issues contradictoires"}})

    # KPI par catégorie : somme des catégories d'un jour, et les deux commandes faites à la main.
    category_rows = first["sales_daily_category"]["rows"]
    category_by_day = {}
    for r in category_rows:
        if r["currency"] == "EUR":
            category_by_day[r["sales_date"]] = category_by_day.get(r["sales_date"], 0) + r["revenue_cents"]
    product_category = {p["product_id"]: p["category"] for p in first["products"]["rows"]}
    lines_of = {}
    for line in sorted(first["order_items"]["rows"], key=lambda r: r["line_no"]):
        lines_of.setdefault(line["order_id"], []).append(line)
    two, missing = extras["deux_categories"], extras["hors_catalogue"]
    two_found = [product_category.get(line["product_id"]) for line in lines_of.get(two["order_id"], [])]
    missing_lines = lines_of.get(missing["order_id"], [])
    unknown_rows = [r for r in category_rows if r["category"] == "unknown"]
    known_category = [
        {"cas": "commande sur deux catégories", "order_id": two["order_id"],
         "statut": orders_table.get(two["order_id"], {}).get("status"), "categories": two_found,
         "total_cents": orders_table.get(two["order_id"], {}).get("total_cents"),
         "conforme": orders_table.get(two["order_id"], {}).get("status") == "confirmee"
         and two_found == two["categories"]
         and orders_table[two["order_id"]]["total_cents"] == two["total_cents"]},
        {"cas": "produit hors catalogue", "order_id": missing["order_id"],
         "statut": orders_table.get(missing["order_id"], {}).get("status"),
         "categories": [product_category.get(line["product_id"], "unknown") for line in missing_lines],
         "total_cents": orders_table.get(missing["order_id"], {}).get("total_cents"),
         # Le producteur ne vend que des produits du catalogue : la ligne unknown du jour, c'est cette commande.
         "conforme": [line["product_id"] for line in missing_lines] == [missing["product_id"]]
         and missing["product_id"] not in product_category
         and [(r["orders"], r["quantity"], r["revenue_cents"]) for r in unknown_rows]
         == [(1, missing["quantity"], missing["total_cents"])]},
    ]
    gaps = next((dict(part.split("=", 1) for part in line.split() if "=" in part)
                 for line in curated_lines if line.startswith("curated catalogue produits=")), {})

    expected_motifs = {}
    for r in ref["quarantine"]:
        expected_motifs[r["motif"]] = expected_motifs.get(r["motif"], 0) + 1
    found_motifs = {}
    for r in first["quarantine"]["rows"]:
        found_motifs[r["motif"]] = found_motifs.get(r["motif"], 0) + 1
    incoherent = producer["incoherent"]
    duration = next((float(p.split("=")[1]) for line in curated_lines if "duree_s=" in line
                     for p in line.split() if p.startswith("duree_s=")), None)
    staged_rows = oracle["evenements_valides"]
    files = {name: {k: first[name][k] for k in ("lignes", "fichiers", "taille_moyenne_ko", "version")}
             for name in [*TABLES, "sales_daily", "sales_daily_category"]}

    checks = [
        ("messages relus dans Kafka = messages attendus", oracle["messages_lus"] == oracle["messages_attendus"]),
        ("chaîne raw, staging et KPI à jour avant le lancement du job", chain_caught_up),
        ("job curate-events terminé sans écart (code 0, tous ses contrôles OK, dont le bilan lus = retenus + quarantaine)",
         first_code == 0 and bool(job_checks) and all(line.startswith("curated OK") for line in job_checks)),
        *[(f"{name} = {sources.get(name, 'référence Kafka')} : 0 ligne absente, 0 en trop, 0 différente", exact[name])
          for name in keys],
        ("motifs de quarantaine = référence, une ligne par événement écarté", found_motifs == expected_motifs),
        ("chaque incohérence envoyée retrouvée en quarantaine avec son motif",
         all(found_motifs.get(m, 0) > 0 for m in ("issue sans création", "issues contradictoires",
                                                  "montant de l'issue différent de la création",
                                                  "somme des lignes différente du total", "paiement sans commande",
                                                  "montant du paiement différent de la commande",
                                                  "stock au-delà de la capacité", "champ obligatoire absent : warehouse_id"))),
        ("4 commandes connues retrouvées comme attendu", all(k["conforme"] for k in known)),
        ("KPI temps réel = référence Kafka, jour par jour", kpi_table == oracle["kpi"]),
        ("KPI temps réel = ventes curated + confirmations écartées en quarantaine, jour par jour", kpi_table == reconciled),
        ("par jour, somme des catégories de sales_daily_category = chiffre d'affaires de sales_daily",
         bool(category_by_day) and category_by_day == {d: r["revenue_cents"] for d, r in daily_table.items()
                                                     if r["revenue_cents"]}),
        ("2 commandes connues du KPI par catégorie : deux catégories, et produit hors catalogue rangé en unknown",
         all(k["conforme"] for k in known_category)),
        ("job : 1 ligne sans produit au catalogue, celle de la commande faite à la main, et aucune à un autre prix",
         (gaps.get("lignes_sans_produit"), gaps.get("lignes_prix_different")) == ("1", "0")),
        ("second lancement identique au premier, tables réécrites (version + 1)", second_code == 0 and repeat and rewritten),
        ("contre-épreuve : référence qui compte deux fois les confirmations republiées différente de sales_daily",
         compare(oracle["contre_republiees"], first["sales_daily"]["rows"], keys["sales_daily"])["differentes"] > 0),
        ("contre-épreuve : référence sans la règle des lignes différente de orders",
         compare(oracle["contre_sans_lignes"], first["orders"]["rows"], "order_id")["en_trop"] == 0
         and compare(oracle["contre_sans_lignes"], first["orders"]["rows"], "order_id")["absentes"] > 0),
        ("contre-épreuve : référence qui compte aussi les commandes refusées différente de sales_daily_category",
         compare(ref["contre_refusees"], category_rows, keys["sales_daily_category"])["differentes"] > 0),
    ]
    results = {
        "execution_utc": STAMP, "prefixe": PREFIX, "commandes": ORDERS, "stock": STOCK, "entrepots": WAREHOUSES,
        "envoi_s": round(sent_s, 1),
        "reference_kafka": {k: oracle[k] for k in ("messages_attendus", "messages_lus", "rejets_staging",
                                                   "evenements_valides", "par_type")},
        "producteur": {k: producer[k] for k in ("orders", "confirmed", "failed", "revenue_cents", "duplicates",
                                                 "replays", "payments_failed")},
        "incoherences_envoyees": {k: len(v) for k, v in incoherent.items()},
        "tables": tables, "motifs_quarantaine": found_motifs, "commandes_connues": known,
        "commandes_connues_categorie": known_category,
        "ventes_par_categorie": sorted(category_rows, key=lambda r: (r["sales_date"], -r["revenue_cents"])),
        "catalogue": {"produits": first["products"]["lignes"], **gaps},
        "kpi_temps_reel": kpi_table, "ventes_curated_eur": {d: {k: r[k] for k in ("orders", "revenue_cents")}
                                                            for d, r in daily_table.items()},
        "confirmations_ecartees": explained, "controles_job": job_checks,
        "mesures": {"duree_job_s": duration, "duree_conteneur_s": round(first_s, 1),
                    "second_lancement_s": round(second_s, 1), "evenements_staging": staged_rows,
                    "evenements_par_s": round(staged_rows / duration) if duration else None, "fichiers": files},
        "verifications": [{"verification": c, "ok": ok} for c, ok in checks], "etapes": STEPS,
    }
    results["statut"] = "OK" if all(ok for _, ok in checks) else "ECHEC"
    (RUN / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    m = results["mesures"]
    lines = [
        "# Preuve de la zone curated des événements Kafka",
        "",
        f"Exécution UTC : {STAMP}. Statut : **{results['statut']}**.",
        "",
        f"Scénario : {ORDERS['count']} commandes à {ORDERS['rate']}/s avec leurs paiements, "
        f"{int(ORDERS['duplicates'] * 100)} % de doublons, {int(ORDERS['replays'] * 100)} % de confirmations republiées, "
        f"{int(ORDERS['invalid'] * 100)} % de messages cassés (quarantaine de staging) et {int(ORDERS['incoherent'] * 100)} % "
        f"de commandes incohérentes (quarantaine curated) ; {STOCK['count']} opérations de stock et "
        f"{WAREHOUSES['count']} mises à jour d'entrepôts ; 3 états d'entrepôt dont 2 au-delà de la capacité, 2 mouvements "
        "sans entrepôt et 5 clics ; 2 commandes confirmées faites à la main, l'une sur deux catégories, l'autre avec un "
        "produit absent du catalogue. Le catalogue est déposé en zone raw puis contrôlé en staging. La chaîne raw, "
        "staging et KPI temps réel tourne sur des tables propres au run ; une fois à jour, curate-events est lancé deux "
        "fois sur le staging du run.",
        "",
        "Référence indépendante : relecture de Kafka sur la plage exacte, règle de staging, doublons retirés, puis "
        "règles métier réécrites en Python, table par table. Pour les ventes par catégorie, la catégorie de chaque ligne "
        "est relue dans le fichier du catalogue, sans passer par le lake.",
        "",
        "| Vérification | Statut |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        "## Tables comparées à la référence",
        "",
        "| Table | Attendues | Trouvées | Absentes | En trop | Différentes | Fichiers | Taille moyenne |",
        "|---|---|---|---|---|---|---|---|",
        *[f"| {name} | {c['attendues']} | {c['trouvees']} | {c['absentes']} | {c['en_trop']} | {c['differentes']} | "
          f"{files.get(name, {}).get('fichiers', '')} | {files.get(name, {}).get('taille_moyenne_ko', '')} Ko |"
          for name, c in tables.items()],
        "",
        "## Quarantaine curated, par motif",
        "",
        "| Motif | Événements |",
        "|---|---|",
        *[f"| {motif} | {n} |" for motif, n in sorted(found_motifs.items())],
        "",
        f"Incohérences envoyées par le producteur : {results['incoherences_envoyees']}. Une commande écartée y figure "
        "avec tous ses événements ; ses paiements portent le motif « commande en quarantaine ».",
        "",
        "## Commandes connues",
        "",
        "| Cas | order_id | Statut | Total | Paiement | Événements | Conforme |",
        "|---|---|---|---|---|---|---|",
        *[f"| {k['cas']} | {k['order_id']} | {k['statut']} | {k['total_cents']} | {k['paiement']} | "
          f"{k['evenements_fusionnes']} | {'oui' if k['conforme'] else 'non'} |" for k in known],
        "",
        "## Ventes par jour et KPI temps réel",
        "",
        "| Jour | KPI temps réel | Ventes curated | Confirmations écartées | KPI = ventes + écartées |",
        "|---|---|---|---|---|",
        *[f"| {day} | {k['orders']} cmd, {k['revenue_cents']} c | {daily_table.get(day, {}).get('orders', 0)} cmd, "
          f"{daily_table.get(day, {}).get('revenue_cents', 0)} c | {explained.get(day, {}).get('orders', 0)} cmd, "
          f"{explained.get(day, {}).get('revenue_cents', 0)} c | {'oui' if reconciled.get(day) == k else 'non'} |"
          for day, k in kpi_table.items()],
        "",
        "## Ventes par jour et catégorie",
        "",
        f"Commandes croisées avec le catalogue par product_id : {first['products']['lignes']} produits, "
        f"{gaps.get('lignes_sans_produit')} ligne sans produit au catalogue, {gaps.get('lignes_prix_different')} à un "
        "autre prix. Une commande sur deux catégories compte dans chacune : les commandes ne s'additionnent pas.",
        "",
        "| Jour | Catégorie | Commandes | Unités | Chiffre d'affaires (centimes) |",
        "|---|---|---|---|---|",
        *[f"| {r['sales_date']} | {r['category']} | {r['orders']} | {r['quantity']} | {r['revenue_cents']} |"
          for r in results["ventes_par_categorie"]],
        *[f"| {day} | **total** | | | {cents} (sales_daily : {daily_table.get(day, {}).get('revenue_cents')}) |"
          for day, cents in sorted(category_by_day.items())],
        "",
        "| Cas | order_id | Statut | Catégories de ses lignes | Total | Conforme |",
        "|---|---|---|---|---|---|",
        *[f"| {k['cas']} | {k['order_id']} | {k['statut']} | {', '.join(map(str, k['categories']))} | "
          f"{k['total_cents']} | {'oui' if k['conforme'] else 'non'} |" for k in known_category],
        "",
        "## Mesures",
        "",
        f"Job : {m['duree_job_s']} s pour {staged_rows} événements de staging, soit {m['evenements_par_s']} événements/s "
        f"({m['duree_conteneur_s']} s avec le démarrage du conteneur ; second lancement {m['second_lancement_s']} s).",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for c, ok in checks:
        print(f"{'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"zone curated : {results['statut']} ({RUN.name})")
    return 0 if results["statut"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
