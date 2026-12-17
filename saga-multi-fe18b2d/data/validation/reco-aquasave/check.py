"""Recalcule les recommandations AquaSave depuis le fichier du catalogue et les compare aux tables du lake.

Lancé par validate.py dans l'image market-data (service reco-aquasave), avec data/validation monté sur /validation.
Le texte des fiches, la similarité, le choix des voisins, la popularité et la cascade sont réécrits ici en Python pur,
sans rien reprendre du job. Seul le modèle d'embedding est le même : lui se mesure par la part des voisins de même
catégorie, une information qu'il ne reçoit pas. Contre-épreuve : les fiches mélangées entre les produits.
Résultat en JSON sur la dernière ligne.
"""
import json
import math
import os
import random
from collections import defaultdict
from datetime import datetime, time, timedelta

from deltalake import DeltaTable
from fastembed import TextEmbedding

from load_catalog import SOURCE_FILE

K, DEPTH, WINDOW, WINDOWS = 4, 10, 365, (30, 90, 365)
SHUFFLES = 200
OPTIONS = {
    "AWS_ENDPOINT_URL": os.environ["MINIO_ENDPOINT"], "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
    "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true",
}


def table(path):
    return DeltaTable(f"s3://{path}", storage_options=OPTIONS).to_pyarrow_table().to_pylist()


def text(product):
    parts = [product["name"], product.get("description")]
    parts += [f"{key.replace('_', ' ')} : {value}" for key, value in (product.get("attributes") or {}).items()]
    return ". ".join(p.rstrip(". ") for p in parts if p)


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b)) / math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))


def nearest(sim, active):
    # Les K fiches actives les plus proches ; à similarité égale, le plus petit identifiant.
    return {p: sorted(((sim[p][q], q) for q in active if q != p), key=lambda s: (-s[0], s[1]))[:K] for p in sim}


def same_category(near, category):
    pairs = [(p, q) for p, found in near.items() for _, q in found]
    return sum(category[p] == category[q] for p, q in pairs) / len(pairs)


def popularity(products, as_of):
    # Commandes confirmées strictement avant l'instantané, dans la devise de la fiche.
    cut = datetime.combine(as_of, time())
    confirmed = {o["order_id"]: o for o in table("curated/events/orders")
                 if o["status"] == "confirmee" and o["outcome_at"].replace(tzinfo=None) < cut}
    stats = {p: {"cents": 0, "items": 0, "total": set(), **{w: set() for w in WINDOWS}} for p in products}
    for line in table("curated/events/order_items"):
        order = confirmed.get(line["order_id"])
        product = int(line["product_id"]) if line["product_id"].isdigit() else None
        if order is None or product not in products or order["currency"] != products[product]["currency"]:
            continue
        s = stats[product]
        s["cents"] += line["line_cents"]
        s["items"] += line["quantity"]
        s["total"].add(line["order_id"])
        for w in WINDOWS:
            if order["outcome_at"].replace(tzinfo=None) >= cut - timedelta(days=w):
                s[w].add(line["order_id"])
    return stats


def cascade(products, active, stats, near):
    def order(p):
        return -len(stats[p][WINDOW]), -len(stats[p]["total"]), p

    popular = sorted((p for p in active if stats[p][WINDOW]), key=order)
    by_category = defaultdict(list)
    for p in popular:
        by_category[products[p]["category"]].append(p)
    lists = {}
    for anchor in [*products, None]:
        steps = []
        if anchor is not None:
            close = sorted(near[anchor], key=lambda s: (-s[0], *order(s[1])))
            steps.append(("similaire", [(q, s) for s, q in close]))
            steps.append(("categorie", [(q, None) for q in by_category[products[anchor]["category"]]]))
        steps.append(("populaire", [(q, None) for q in popular]))
        out, seen = [], {anchor}
        for reason, candidates in steps:
            for q, similarity in candidates:
                if q not in seen and len(out) < DEPTH:
                    out.append((q, reason, similarity))
                    seen.add(q)
        lists[anchor] = out
    return lists


def compare(expected, lake, same):
    return {"attendues": len(expected), "lake": len(lake), "absentes": len(expected.keys() - lake.keys()),
            "en_trop": len(lake.keys() - expected.keys()),
            "differentes": sum(not same(expected[k], lake[k]) for k in expected.keys() & lake.keys())}


def close(a, b, tolerance=1e-6):
    return a == b if a is None or b is None else abs(a - b) <= tolerance


def main():
    products = {p["product_id"]: p for p in json.loads(SOURCE_FILE.read_text(encoding="utf-8"))["products"]}
    active = sorted(p for p, product in products.items() if product["status"] == "active")
    category = {p: product["category"] for p, product in products.items()}
    texts = {p: text(product) for p, product in products.items()}
    model = TextEmbedding(os.environ["EMBEDDING_MODEL"], cache_dir=os.environ["EMBEDDING_MODEL_DIR"], local_files_only=True)
    vectors = dict(zip(texts, ([float(x) for x in v] for v in model.embed(list(texts.values())))))
    sim = {p: {q: cosine(vectors[p], vectors[q]) for q in products if q != p} for p in products}
    near = nearest(sim, active)

    lake_lists = table("consumption/reco/aquasave_recommendations")
    lake_features = table("consumption/features/aquasave_products")
    lake_vectors = {r["product_id"]: r for r in table("consumption/features/aquasave_embeddings")}
    lake_status = {r["product_id"]: r["status"] for r in table("consumption/reco/aquasave_catalog")}
    snapshots = sorted({r["as_of"] for r in lake_lists + lake_features})
    as_of = snapshots[-1]
    stats = popularity(products, as_of)
    lists = cascade(products, active, stats, near)

    expected_lists = {(p, rank): row for p, rows in lists.items() for rank, row in enumerate(rows, start=1)}
    found_lists = {(r["product_id"], r["rank"]): (r["recommended_id"], r["reason"], r["similarity"]) for r in lake_lists}
    expected_features = {
        p: (category[p], (2 * s["cents"] + s["items"]) // (2 * s["items"]) if s["items"] else products[p]["price_cents"],
            products[p]["currency"], *(len(s[w]) for w in WINDOWS), len(s["total"]))
        for p, s in stats.items()}
    found_features = {r["product_id"]: (r["category"], r["avg_price_cents"], r["currency"],
                                         *(r[f"orders_{w}d"] for w in WINDOWS), r["orders_total"]) for r in lake_features}
    expected_vectors = {p: (texts[p], vectors[p]) for p in products}
    found_vectors = {p: (r["text"], r["embedding"]) for p, r in lake_vectors.items()}

    # Contre-épreuve : chaque produit reçoit la fiche d'un autre. Les voisins n'ont plus de raison d'être de sa catégorie.
    rng = random.Random(7)
    shuffled = []
    for _ in range(SHUFFLES):
        other = dict(zip(products, rng.sample(list(products), len(products))))
        mixed = {p: {q: sim[other[p]][other[q]] for q in products if q != p} for p in products}
        shuffled.append(same_category(nearest(mixed, active), category))
    first = dict(zip(products, random.Random(7).sample(list(products), len(products))))
    mixed_near = nearest({p: {q: sim[first[p]][first[q]] for q in products if q != p} for p in products}, active)
    mixed_lists = cascade(products, active, stats, mixed_near)
    mixed_expected = {(p, rank): row for p, rows in mixed_lists.items() for rank, row in enumerate(rows, start=1)}

    chance = sum(sum(category[q] == category[p] for q in active if q != p) / len([q for q in active if q != p])
                 for p in products) / len(products)
    # Exemple du rapport : le produit dont le premier voisin est le plus proche.
    example = max(products, key=lambda p: near[p][0][0])
    print(json.dumps({
        "instantanes": [str(d) for d in snapshots],
        "produits": len(products), "actifs": len(active), "vendus": sum(bool(s[WINDOW]) for s in stats.values()),
        "listes": compare(expected_lists, found_lists, lambda a, b: a[:2] == b[:2] and close(a[2], b[2])),
        "variables": compare(expected_features, found_features, lambda a, b: a == b),
        "vecteurs": compare(expected_vectors, found_vectors,
                            lambda a, b: a[0] == b[0] and all(close(x, y, 1e-5) for x, y in zip(a[1], b[1]))),
        "statuts_identiques": lake_status == {p: product["status"] for p, product in products.items()},
        "meme_categorie": same_category(near, category), "hasard": chance,
        "melanges": {"essais": SHUFFLES, "moyenne": sum(shuffled) / SHUFFLES, "max": max(shuffled)},
        "contre_epreuve": compare(mixed_expected, found_lists, lambda a, b: a[:2] == b[:2] and close(a[2], b[2])),
        "servies": {str(p): [(q, reason) for q, reason, _ in rows[:K]] for p, rows in lists.items() if p is not None},
        "sans_produit": [(q, reason) for q, reason, _ in lists[None][:K]],
        "exemple": {"produit": example, "nom": products[example]["name"], "categorie": category[example],
                    "recommandations": [(q, products[q]["name"], category[q], round(s, 3)) for s, q in near[example]]},
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
