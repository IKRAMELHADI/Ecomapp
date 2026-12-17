import json
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
from fastembed import TextEmbedding
from pyspark.sql import Window
from pyspark.sql import functions as F

from curate_events import CURATED_ROOT
from features_olist import FEATURES_ROOT, WINDOWS
from reco_olist import K, RECO_ROOT, recommend
from spark import spark_session

PRODUCTS_TABLE = f"{FEATURES_ROOT}/aquasave_products"
EMBEDDINGS_TABLE = f"{FEATURES_ROOT}/aquasave_embeddings"
RECOMMENDATIONS_TABLE = f"{RECO_ROOT}/aquasave_recommendations"
CATALOG_TABLE = f"{RECO_ROOT}/aquasave_catalog"
# Mesuré sur les 24 fiches du catalogue de départ : 35 % des 4 voisins sont de la même catégorie, contre 13 % au
# hasard. multilingual-e5-large monte à 38,5 %, pour 2,2 Go au lieu de 0,2 (data/validation/reco-aquasave/models.py).
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
MODEL_DIR = os.environ.get("EMBEDDING_MODEL_DIR", "/opt/models")
# Fenêtre de popularité choisie sur Olist par reco_olist.py : AquaSave n'a pas d'historique pour la choisir.
WINDOW = int(os.environ.get("RECO_WINDOW_DAYS", "365"))
# Orders ne prend qu'un produit par commande : pas de co-achat, la première étape est la similarité des fiches.
REASON, MODEL = "similaire", "similarite"


def product_text(name, description, attributes):
    # Sans la catégorie : elle sert à contrôler les voisins, pas à les trouver.
    parts = [name, description]
    parts += [f"{key.replace('_', ' ')} : {value}" for key, value in json.loads(attributes or "{}").items()]
    return ". ".join(p.rstrip(". ") for p in parts if p)


def embed(texts):
    # Modèle pris à la construction de l'image : aucun appel réseau au lancement.
    model = TextEmbedding(EMBEDDING_MODEL, cache_dir=MODEL_DIR, local_files_only=True)
    return [[float(x) for x in vector] for vector in model.embed(texts)]


def similarities(vectors):
    # Similarité cosinus de chaque paire ordonnée de produits, sans le produit lui-même.
    ids = sorted(vectors)
    v = np.array([vectors[i] for i in ids], dtype=float)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    sim = v @ v.T
    return [(a, b, float(sim[i, j])) for i, a in enumerate(ids) for j, b in enumerate(ids) if a != b]


def nearest(pairs, active, k=K):
    # Les k fiches actives les plus proches. Au-delà, la similarité ne fait plus que classer tout le catalogue :
    # la catégorie puis la popularité prennent le relais.
    closest = Window.partitionBy("product_id").orderBy(F.desc("similarity"), "other_product_id")
    return (
        pairs.join(active.select(F.col("product_id").alias("other_product_id")), "other_product_id")
        .withColumn("pos", F.row_number().over(closest)).where(F.col("pos") <= k).drop("pos")
    )


def product_features(products, orders, items, as_of):
    # Point-in-time, comme features_olist.py : seules les commandes confirmées strictement avant as_of, à 0 h UTC.
    at = F.col("outcome_at")
    confirmed = orders.where((F.col("status") == "confirmee") & (at < F.lit(as_of).cast("timestamp")))
    windows = [
        F.countDistinct(F.when(at >= F.date_sub(F.lit(as_of), days).cast("timestamp"), F.col("order_id"))).alias(f"orders_{days}d")
        for days in WINDOWS
    ]
    counts = [f"orders_{days}d" for days in WINDOWS] + ["orders_total"]
    # Par devise : une vente dans une autre devise que celle de la fiche ne compte pas, comme dans le KPI.
    sold = (
        items.join(confirmed.select("order_id", "outcome_at", "currency"), "order_id")
        .groupBy("product_id", "currency")
        .agg(*windows, F.countDistinct("order_id").alias("orders_total"), F.sum("line_cents").alias("sold_cents"),
             F.sum("quantity").alias("sold_items"))
    )
    return (
        products.join(sold, ["product_id", "currency"], "left").fillna(0, counts)
        .select(
            F.lit(as_of).alias("as_of"), F.col("product_id").cast("long").alias("product_id"), "category",
            # Prix moyen de vente ; pour un produit jamais vendu, le prix du catalogue.
            F.coalesce(F.round(F.col("sold_cents") / F.col("sold_items")).cast("long"), "price_cents").alias("avg_price_cents"),
            "currency", *counts,
        )
    )


def recommendations(features, catalog, pairs, k=K):
    # Voisins choisis parmi les fiches actives ; l'API revérifie le statut au moment de servir.
    active = features.join(catalog.where(F.col("status") == "active").select("product_id"), "product_id")
    near = nearest(pairs, active, k)
    visitor = features.select("as_of").distinct().select(
        "as_of", F.lit(None).cast("long").alias("product_id"), F.lit(None).cast("string").alias("category"))
    anchors = features.select("as_of", "product_id", "category").unionByName(visitor)
    return (
        recommend(anchors, active, near, WINDOW, "cascade", pair_reason=REASON, strength="similarity")
        .join(near.select("product_id", F.col("other_product_id").alias("recommended_id"), "similarity"),
              ["product_id", "recommended_id"], "left")
        .select("as_of", "product_id", "rank", "recommended_id", "reason", "similarity", F.lit(MODEL).alias("model"),
                F.lit(WINDOW).alias("window_days"), F.lit(EMBEDDING_MODEL).alias("embedding_model"))
    )


def same_category_rates(neighbours, categories, active):
    # Part des voisins de la même catégorie que le produit, et part qu'un tirage au hasard parmi les fiches actives
    # donnerait.
    found = [categories[p] == categories[q] for p, q in neighbours]
    chance = []
    for p in {p for p, _ in neighbours}:
        others = [q for q in active if q != p]
        chance.append(sum(categories[q] == categories[p] for q in others) / len(others))
    return sum(found) / len(found), sum(chance) / len(chance)


def checks(features, embeddings, recommendations, catalog, k=K):
    products = catalog.count()
    active = catalog.where(F.col("status") == "active")
    reachable = active.count()
    # Un produit actif ne se compte pas parmi ses propres voisins.
    expected = catalog.withColumn(
        "expected", F.least(F.lit(k), F.lit(reachable) - (F.col("status") == "active").cast("int")))
    similar = recommendations.where(F.col("reason") == REASON).groupBy("product_id").agg(F.count(F.lit(1)).alias("found"))
    short = expected.join(similar, "product_id", "left").where(F.coalesce("found", F.lit(0)) != F.col("expected")).count()
    itself = recommendations.where(F.col("product_id") == F.col("recommended_id")).count()
    twice = recommendations.count() - recommendations.select("product_id", "recommended_id").distinct().count()
    inactive = recommendations.join(active.select(F.col("product_id").alias("recommended_id")), "recommended_id",
                                    "left_anti").count()
    return [
        ("produits avec variables = produits du catalogue", features.count(), products),
        ("produits avec vecteur = produits du catalogue", embeddings.count(), products),
        (f"produits sans leurs {k} voisins actifs", short, 0),
        ("produits qui se recommandent eux-mêmes", itself, 0),
        ("produits recommandés deux fois au même produit", twice, 0),
        ("produits recommandés inactifs ou absents du catalogue", inactive, 0),
    ]


def main():
    spark = spark_session("reco_aquasave")
    spark.sparkContext.setLogLevel("WARN")
    products = spark.read.format("delta").load(f"{CURATED_ROOT}/products").cache()
    orders = spark.read.format("delta").load(f"{CURATED_ROOT}/orders")
    items = spark.read.format("delta").load(f"{CURATED_ROOT}/order_items")
    rows = products.orderBy("product_id").collect()
    if not rows:
        print("reco catalogue vide en zone curated : lancer load-catalog, stage-catalog puis curate-events", flush=True)
        spark.stop()
        return 1

    computed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    # Instantané daté du lendemain : il compte toutes les ventes connues, et « strictement avant as_of » reste vrai.
    as_of = computed_at.date() + timedelta(days=1)
    texts = {int(r["product_id"]): product_text(r["name"], r["description"], r["attributes"]) for r in rows}
    vectors = dict(zip(texts, embed(list(texts.values()))))

    features = product_features(products, orders, items, as_of).cache()
    embeddings = spark.createDataFrame(
        [(as_of, p, texts[p], vectors[p], EMBEDDING_MODEL) for p in texts],
        "as_of date, product_id long, text string, embedding array<float>, embedding_model string")
    pairs = spark.createDataFrame([(as_of, a, b, s) for a, b, s in similarities(vectors)],
                                  "as_of date, product_id long, other_product_id long, similarity double")
    catalog = products.select(F.col("product_id").cast("long").alias("product_id"), "status")
    recommended = recommendations(features, catalog, pairs)

    lineage = [F.lit(products.agg(F.max("curated_at")).first()[0]).alias("curated_run_ts"),
               F.lit(computed_at).alias("computed_at")]
    built = {PRODUCTS_TABLE: features, EMBEDDINGS_TABLE: embeddings, RECOMMENDATIONS_TABLE: recommended,
             CATALOG_TABLE: catalog}
    for path, df in built.items():
        (df.select("*", *lineage).coalesce(1).write.format("delta")
         .mode("overwrite").option("overwriteSchema", "true").save(path))
    features, embeddings, listed, catalog = (spark.read.format("delta").load(path) for path in built)

    failed = 0
    for label, value, expected in checks(features, embeddings, listed, catalog):
        state = "OK" if value == expected else "ALERTE"
        failed += state == "ALERTE"
        print(f"reco {state} {label} valeur={value} attendu={expected}", flush=True)
    categories = {r.product_id: r.category for r in features.collect()}
    reachable = [r.product_id for r in catalog.where(F.col("status") == "active").collect()]
    similar = [(r.product_id, r.recommended_id) for r in listed.where(F.col("reason") == REASON).collect()]
    if similar:
        rate, chance = same_category_rates(similar, categories, reachable)
        print(f"reco voisins={len(similar)} meme_categorie={rate:.1%} hasard={chance:.1%}", flush=True)
    per_reason = {r.reason: r["count"] for r in listed.groupBy("reason").count().collect()}
    visitor = listed.where(F.col("product_id").isNull()).count()
    sold = features.where(F.col(f"orders_{WINDOW}d") > 0).count()
    print(f"reco produits={len(categories)} actifs={len(reachable)} vendus_sur_{WINDOW}j={sold} "
          f"lignes={','.join(f'{k}:{v}' for k, v in sorted(per_reason.items()))} liste_sans_produit={visitor}", flush=True)
    if not visitor:
        print("reco liste sans produit consulté vide : aucune commande confirmée en zone curated", flush=True)
    print(f"reco modèle={MODEL} vecteurs={EMBEDDING_MODEL} instantané={as_of} "
          f"tables={PRODUCTS_TABLE},{EMBEDDINGS_TABLE},{RECOMMENDATIONS_TABLE},{CATALOG_TABLE}", flush=True)
    spark.stop()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
