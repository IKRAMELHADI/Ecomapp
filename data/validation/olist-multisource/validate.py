# Recalcule le KPI par date et catégorie directement depuis les CSV Olist, sans Spark, et le compare au lake.
# Depuis la racine du dépôt, après load-olist, stage-olist et curate-olist :
#   docker compose run --rm -e PYTHONPATH=/app -v ./data/validation/olist-multisource:/validation \
#     -v ./data/raw/olist:/olist:ro --entrypoint python curate-olist /validation/validate.py
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

OLIST = Path("/olist")
OUT = Path(__file__).resolve().parent
SOURCE_TZ = ZoneInfo("America/Sao_Paulo")
# Règles réécrites ici volontairement : le recalcul ne doit rien réutiliser du job qu'il contrôle.
NOT_SALES = {"canceled", "unavailable"}
KNOWN_ORDER = "e481f51cbdc54678b7cc49136f2d6af7"


def rows(name):
    with (OLIST / name).open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def cents(value):
    return int(Decimal(value) * 100)


def utc_date(local):
    return datetime.strptime(local, "%Y-%m-%d %H:%M:%S").replace(tzinfo=SOURCE_TZ).astimezone(timezone.utc).date()


def load_source():
    english = {r["product_category_name"]: r["product_category_name_english"] for r in rows("product_category_name_translation.csv")}
    category = {}
    for r in rows("olist_products_dataset.csv"):
        name = r["product_category_name"].strip()
        category[r["product_id"]] = english.get(name) or name or "unknown"
    orders = {r["order_id"]: r for r in rows("olist_orders_dataset.csv")}
    items = list(rows("olist_order_items_dataset.csv"))
    return category, orders, items


def expected_kpi(category, orders, items):
    kpi = defaultdict(lambda: {"orders": set(), "items": 0, "revenue_cents": 0, "freight_cents": 0})
    for item in items:
        order = orders[item["order_id"]]
        if order["order_status"] in NOT_SALES:
            continue
        cell = kpi[(utc_date(order["order_purchase_timestamp"]).isoformat(), category[item["product_id"]])]
        cell["orders"].add(item["order_id"])
        cell["items"] += 1
        cell["revenue_cents"] += cents(item["price"])
        cell["freight_cents"] += cents(item["freight_value"])
    return {k: (len(v["orders"]), v["items"], v["revenue_cents"], v["freight_cents"]) for k, v in kpi.items()}


def pick_orders(orders, items):
    with_items = {i["order_id"] for i in items}
    canceled = next(o for o in sorted(orders) if orders[o]["order_status"] == "canceled" and o in with_items)
    # Achat après 21 h à São Paulo : la date UTC est celle du lendemain.
    late = next(
        o for o in sorted(orders)
        if o in with_items and orders[o]["order_status"] == "delivered" and orders[o]["order_purchase_timestamp"][11:13] >= "21"
    )
    return [KNOWN_ORDER, canceled, late]


def main():
    from pyspark.sql import functions as F

    from curate_olist import CURATED_ROOT, DAILY_TABLE
    from spark import spark_session
    from stage_olist import STAGING_ROOT

    category, orders, items = load_source()
    expected = expected_kpi(category, orders, items)

    spark = spark_session("validate_olist_kpi")
    spark.sparkContext.setLogLevel("ERROR")
    daily = spark.read.format("delta").load(DAILY_TABLE)
    lake = {
        (r.purchase_date.isoformat(), r.category): (r.orders, r.items, r.revenue_cents, r.freight_cents)
        for r in daily.collect()
    }
    sales = spark.read.format("delta").load(f"{CURATED_ROOT}/sales")
    quarantine = spark.read.format("delta").load(f"{STAGING_ROOT}/_quarantine")
    rejected = {r.table: r["count"] for r in quarantine.groupBy("table").count().collect()}

    missing = sorted(set(expected) - set(lake))
    extra = sorted(set(lake) - set(expected))
    different = sorted(k for k in set(expected) & set(lake) if expected[k] != lake[k])
    duplicates = {
        "kpi": daily.count() - daily.select("purchase_date", "category").distinct().count(),
        "sales": sales.count() - sales.select("order_id", "order_item_id").distinct().count(),
    }

    known = []
    for order_id in pick_orders(orders, items):
        order = orders[order_id]
        source_items = sorted((int(i["order_item_id"]), category[i["product_id"]], cents(i["price"]))
                              for i in items if i["order_id"] == order_id)
        lake_rows = sales.where(F.col("order_id") == order_id).orderBy("order_item_id").collect()
        lake_items = [(r.order_item_id, r.category, r.price_cents) for r in lake_rows]
        known.append({
            "commande": order_id,
            "statut": order["order_status"],
            "achat_sao_paulo": order["order_purchase_timestamp"],
            "date_utc_attendue": utc_date(order["order_purchase_timestamp"]).isoformat(),
            "date_utc_lake": sorted({r.purchase_date.isoformat() for r in lake_rows}),
            "vente_attendue": order["order_status"] not in NOT_SALES,
            "vente_lake": sorted({r.is_sale for r in lake_rows}),
            "articles_source": source_items,
            "articles_lake": lake_items,
        })
    for k in known:
        k["ok"] = (k["date_utc_lake"] == [k["date_utc_attendue"]] and k["vente_lake"] == [k["vente_attendue"]]
                   and k["articles_source"] == k["articles_lake"])

    ok = not (missing or extra or different) and not any(duplicates.values()) and all(k["ok"] for k in known)
    totals = lambda kpi: [sum(v[i] for v in kpi.values()) for i in (1, 2, 3)]
    results = {
        "etat": "OK" if ok else "ECHEC",
        "lignes_attendues": len(expected),
        "lignes_lake": len(lake),
        "absentes_du_lake": missing[:20],
        "en_trop_dans_le_lake": extra[:20],
        "differentes": [{"cle": k, "attendu": expected[k], "lake": lake[k]} for k in different[:20]],
        "totaux_attendus": dict(zip(("articles", "revenue_cents", "freight_cents"), totals(expected))),
        "totaux_lake": dict(zip(("articles", "revenue_cents", "freight_cents"), totals(lake))),
        "doublons": duplicates,
        "quarantaine_staging": rejected,
        "commandes_connues": known,
    }

    run_dir = OUT / f"run-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    run_dir.mkdir(parents=True)
    (run_dir / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    report = [
        "# Preuve multisource Olist : KPI par date et catégorie",
        "",
        f"État : **{results['etat']}**.",
        "",
        "Le KPI est recalculé depuis les CSV d'origine, en Python pur, puis comparé ligne par ligne à "
        "`consumption/olist_sales_daily`.",
        "",
        f"- Lignes (date, catégorie) : {len(expected)} attendues, {len(lake)} dans le lake ; "
        f"{len(missing)} absentes, {len(extra)} en trop, {len(different)} différentes.",
        f"- Totaux attendus : {results['totaux_attendus']}.",
        f"- Totaux du lake : {results['totaux_lake']}.",
        f"- Doublons : {duplicates['kpi']} dans le KPI, {duplicates['sales']} dans `curated/olist/sales`.",
        f"- Quarantaine du staging : {rejected or 'vide'}. Aucune commande, aucun article et aucun produit n'y est : "
        "le recalcul sur tous les CSV est donc comparable." if not {"orders", "order_items", "products"} & set(rejected)
        else f"- Quarantaine du staging : {rejected}. Attention : des lignes utiles au KPI ont été rejetées.",
        "",
        "## Commandes connues",
        "",
        "| Commande | Statut | Achat (São Paulo) | Date UTC attendue | Date UTC lake | Vente attendue | Vente lake | Articles (source = lake) | État |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for k in known:
        report.append(
            f"| {k['commande']} | {k['statut']} | {k['achat_sao_paulo']} | {k['date_utc_attendue']} | "
            f"{', '.join(k['date_utc_lake'])} | {k['vente_attendue']} | {', '.join(map(str, k['vente_lake']))} | "
            f"{k['articles_lake']} | {'OK' if k['ok'] else 'ÉCART'} |"
        )
    (run_dir / "rapport.md").write_text("\n".join(report) + "\n", encoding="utf-8")

    print(f"multisource etat={results['etat']} attendues={len(expected)} lake={len(lake)} absentes={len(missing)} "
          f"en_trop={len(extra)} differentes={len(different)} doublons={duplicates} rapport={run_dir}", flush=True)
    for k in known:
        print(f"  commande {k['commande']} statut={k['statut']} date={k['date_utc_attendue']} ok={k['ok']}", flush=True)
    spark.stop()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
