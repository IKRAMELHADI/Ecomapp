"""Recalcule le feature store Olist depuis les CSV, en Python pur, et le compare aux tables du lake.

Lancé par validate.py dans l'image market-data (service features-olist), avec les CSV montés sur /olist.
Contre-épreuve : les fonctions du job, mais avec des instantanés calculés un jour trop tard et datés du 1er
(une fuite d'un jour sur le futur) : la comparaison doit trouver des écarts. Résultat en JSON sur la dernière ligne.
"""
import csv
import json
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

OLIST = Path("/olist")
SOURCE_TZ = ZoneInfo("America/Sao_Paulo")
# Règles réécrites ici volontairement : le recalcul ne réutilise rien du job qu'il contrôle.
NOT_SALES = {"canceled", "unavailable"}
WINDOWS = (30, 90, 365)
CUTOFFS = ("2018-03-01", "2018-06-01")


def rows(name):
    with (OLIST / name).open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def utc(local):
    return datetime.strptime(local, "%Y-%m-%d %H:%M:%S").replace(tzinfo=SOURCE_TZ).astimezone(timezone.utc).replace(tzinfo=None)


def load_source():
    english = {r["product_category_name"]: r["product_category_name_english"] for r in rows("product_category_name_translation.csv")}
    category = {}
    for r in rows("olist_products_dataset.csv"):
        name = r["product_category_name"].strip()
        category[r["product_id"]] = english.get(name) or name or "unknown"
    bought = {r["order_id"]: utc(r["order_purchase_timestamp"])
              for r in rows("olist_orders_dataset.csv") if r["order_status"] not in NOT_SALES}
    lines = defaultdict(list)
    for r in rows("olist_order_items_dataset.csv"):
        if r["order_id"] in bought:
            lines[(r["order_id"], r["product_id"])].append(int(Decimal(r["price"]) * 100))
    return category, bought, lines


def first_days_after(first, last):
    day, out = first.date().replace(day=1), []
    while day <= last.date():
        day = (day + timedelta(days=32)).replace(day=1)
        out.append(day)
    return out


def reference(category, bought, lines):
    times = [bought[o] for o, _ in lines]
    dates = first_days_after(min(times), max(times))
    baskets = defaultdict(set)
    for o, p in lines:
        baskets[o].add(p)
    products, pairs = {}, {}
    for day in dates:
        cut = datetime.combine(day, time())
        acc = {}
        for (o, p), prices in lines.items():
            t = bought[o]
            if t >= cut:
                continue
            a = acc.setdefault(p, {"cents": 0, "items": 0, "orders": 0, "windows": [0] * len(WINDOWS), "first": t})
            a["cents"] += sum(prices)
            a["items"] += len(prices)
            a["orders"] += 1
            a["first"] = min(a["first"], t)
            for i, days in enumerate(WINDOWS):
                a["windows"][i] += t >= cut - timedelta(days=days)
        for p, a in acc.items():
            price = int((Decimal(a["cents"]) / a["items"]).quantize(Decimal(1), rounding=ROUND_HALF_UP))
            products[(day.isoformat(), p)] = (category[p], price, *a["windows"], a["orders"], a["first"].isoformat())
        for o, basket in baskets.items():
            if bought[o] < cut:
                for p in basket:
                    for other in basket - {p}:
                        key = (day.isoformat(), p, other)
                        pairs[key] = pairs.get(key, 0) + 1
    return dates, products, pairs


def as_products(df):
    return {(r.as_of.isoformat(), r.product_id): (r.category, r.avg_price_cents, r.orders_30d, r.orders_90d, r.orders_365d,
                                                  r.orders_total, r.first_sale_ts.isoformat()) for r in df.toLocalIterator()}


def as_pairs(df):
    return {(r.as_of.isoformat(), r.product_id, r.other_product_id): r.orders for r in df.toLocalIterator()}


def compare(expected, found):
    missing = sorted(set(expected) - set(found))
    extra = sorted(set(found) - set(expected))
    different = sorted(k for k in set(expected) & set(found) if expected[k] != found[k])
    return {
        "attendues": len(expected), "lake": len(found),
        "absentes": len(missing), "en_trop": len(extra), "differentes": len(different),
        "exemples_absentes": missing[:5], "exemples_en_trop": extra[:5],
        "exemples_differentes": [{"cle": k, "attendu": expected[k], "obtenu": found[k]} for k in different[:5]],
    }


def main():
    from pyspark.sql import functions as F

    from curate_olist import CURATED_ROOT
    from features_olist import PAIRS_TABLE, PRODUCTS_TABLE, copurchase, product_features
    from spark import spark_session

    category, bought, lines = load_source()
    dates, expected_products, expected_pairs = reference(category, bought, lines)

    spark = spark_session("validate_features")
    spark.sparkContext.setLogLevel("ERROR")
    products = spark.read.format("delta").load(PRODUCTS_TABLE)
    pairs = spark.read.format("delta").load(PAIRS_TABLE)
    lake_products, lake_pairs = as_products(products), as_pairs(pairs)

    sales = spark.read.format("delta").load(f"{CURATED_ROOT}/sales")
    late = [d + timedelta(days=1) for d in dates]
    leaked_products = as_products(product_features(sales, late).withColumn("as_of", F.date_sub("as_of", 1)))
    leaked_pairs = as_pairs(copurchase(sales, late).withColumn("as_of", F.date_sub("as_of", 1)))

    cutoffs = {}
    for day in CUTOFFS:
        linked = {p for d, p, _ in lake_pairs if d == day}
        known = sum(1 for d, _ in lake_products if d == day)
        cutoffs[day] = {"produits": known, "paires": sum(1 for d, *_ in lake_pairs if d == day),
                        "produits_avec_co_achat": len(linked)}
    sample = next(k for k in sorted(lake_products) if k[0] == CUTOFFS[1])
    result = {
        "instantanes": [d.isoformat() for d in dates],
        "commandes_ventes": len({o for o, _ in lines}), "lignes_commande_produit": len(lines),
        "produits": compare(expected_products, lake_products),
        "paires": compare(expected_pairs, lake_pairs),
        "contre_epreuve": {"produits": compare(expected_products, leaked_products),
                           "paires": compare(expected_pairs, leaked_pairs)},
        "coupures": cutoffs,
        "exemple": {"cle": sample, "lake": lake_products[sample], "recalcul": expected_products.get(sample)},
    }
    spark.stop()
    print(json.dumps(result, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
