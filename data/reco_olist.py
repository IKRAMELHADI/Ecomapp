import math
import os
import sys
from datetime import date, datetime, timezone

from delta.tables import DeltaTable
from pyspark.sql import Window
from pyspark.sql import functions as F

from curate_olist import CURATED_ROOT, UNKNOWN
from features_olist import PAIRS_TABLE, PRODUCTS_TABLE, WINDOWS, order_lines
from spark import spark_session

RECO_ROOT = os.environ.get("RECO_ROOT", "s3a://consumption/reco")
EVALUATION_TABLE = f"{RECO_ROOT}/olist_evaluation"
RECOMMENDATIONS_TABLE = f"{RECO_ROOT}/olist_recommendations"
# Protocole fixé avant d'écrire le modèle (décision 83) : deux coupures, trois mois de test, 4 produits sur une fiche.
CUTOFFS = [date(2018, 3, 1), date(2018, 6, 1)]
TEST_MONTHS = 3
K, K_REPORT = 4, 10
REASONS = ["co_achat", "categorie", "populaire"]
MODELS = {"popularite": REASONS[2:], "categorie": REASONS[1:], "cascade": REASONS}
CANDIDATES = ["cascade", "categorie"]
EVALUATION_SCHEMA = (
    "cutoff date, test_end date, model string, k int, window_days int, cases long, hits long, hit_rate double, "
    "ci_low double, ci_high double, category_hits long, category_hit_rate double, recommended_products long, "
    "known_products long, coverage double, unreachable long, beats_popularity boolean, adopted boolean, served boolean"
)


def months_later(day, months):
    index = day.month - 1 + months
    return date(day.year + index // 12, index % 12 + 1, 1)


def recommend(anchors, products, pairs, window, model, k=K_REPORT, pair_reason=REASONS[0], strength="orders"):
    # anchors : (as_of, product_id, category), product_id vide pour un visiteur sans produit consulté.
    # pair_reason et strength : nom de la première étape et colonne qui classe ses paires. reco_aquasave.py y met
    # la similarité des fiches, faute de co-achat.
    # Chaque étape garde 2k+1 produits : assez pour remplir k places malgré le produit consulté et les doublons.
    depth = 2 * k + 1
    scored = products.select("as_of", "product_id", "category", F.col(f"orders_{window}d").alias("score"), "orders_total")
    popular = [F.desc("score"), F.desc("orders_total"), "product_id"]
    active = scored.where("score > 0")
    steps = []
    if "co_achat" in MODELS[model]:
        others = scored.select("as_of", F.col("product_id").alias("other_product_id"), "score", "orders_total")
        by_pair = Window.partitionBy("as_of", "product_id").orderBy(
            F.desc(strength), F.desc("score"), F.desc("orders_total"), "other_product_id")
        steps.append(
            pairs.join(others, ["as_of", "other_product_id"])
            .withColumn("pos", F.row_number().over(by_pair)).where(F.col("pos") <= k)
            .join(anchors.select("as_of", "product_id"), ["as_of", "product_id"])
            .select("as_of", "product_id", F.col("other_product_id").alias("recommended_id"),
                    F.lit(REASONS.index("co_achat")).alias("step"), "pos")
        )
    if "categorie" in MODELS[model]:
        by_category = active.withColumn("pos", F.row_number().over(Window.partitionBy("as_of", "category").orderBy(*popular)))
        steps.append(
            anchors.where(F.col("category") != UNKNOWN)
            .join(by_category.where(F.col("pos") <= depth)
                  .select("as_of", "category", F.col("product_id").alias("recommended_id"), "pos"), ["as_of", "category"])
            .select("as_of", "product_id", "recommended_id", F.lit(REASONS.index("categorie")).alias("step"), "pos")
        )
    top = active.withColumn("pos", F.row_number().over(Window.partitionBy("as_of").orderBy(*popular)))
    steps.append(
        anchors.join(F.broadcast(top.where(F.col("pos") <= depth).select("as_of", F.col("product_id").alias("recommended_id"), "pos")),
                     "as_of")
        .select("as_of", "product_id", "recommended_id", F.lit(REASONS.index("populaire")).alias("step"), "pos")
    )

    candidates = steps[0]
    for step in steps[1:]:
        candidates = candidates.unionByName(step)
    first = Window.partitionBy("as_of", "product_id", "recommended_id").orderBy("step", "pos")
    ranked = Window.partitionBy("as_of", "product_id").orderBy("step", "pos")
    return (
        candidates.where(~F.col("recommended_id").eqNullSafe(F.col("product_id")))
        .withColumn("n", F.row_number().over(first)).where("n = 1")
        .withColumn("rank", F.row_number().over(ranked)).where(F.col("rank") <= k)
        .select("as_of", "product_id", "rank", "recommended_id",
                F.element_at(F.array(*[F.lit(r) for r in [pair_reason, *REASONS[1:]]]), F.col("step") + 1).alias("reason"))
    )


def cases_after(sales, cutoff):
    # Un cas : un produit consulté dans une commande de la période de test, les autres produits de la commande étant la cible.
    ts = F.col("order_purchase_ts")
    start, end = F.lit(cutoff).cast("timestamp"), F.lit(months_later(cutoff, TEST_MONTHS)).cast("timestamp")
    lines = order_lines(sales).where((ts >= start) & (ts < end)).select("order_id", "product_id")
    return lines.join(lines.withColumnRenamed("product_id", "target_id"), "order_id").where(F.col("product_id") != F.col("target_id"))


def case_results(cases, recs, catalog, known):
    # Par cas : le meilleur rang qui tombe sur un produit cible, ou sur sa catégorie, et si une cible était déjà vendue.
    cats = catalog.select("product_id", "category")
    targets = (
        cases.join(cats.toDF("target_id", "target_category"), "target_id", "left")
        .join(known.select(F.col("product_id").alias("target_id"), F.lit(True).alias("known")), "target_id", "left")
    )
    proposed = recs.join(cats.toDF("recommended_id", "recommended_category"), "recommended_id", "left")
    same_category = (F.col("recommended_category") == F.col("target_category")) & (F.col("target_category") != UNKNOWN)
    return (
        targets.join(proposed, "product_id", "left")
        .groupBy("order_id", "product_id")
        .agg(
            F.min(F.when(F.col("recommended_id") == F.col("target_id"), F.col("rank"))).alias("hit_rank"),
            F.min(F.when(same_category, F.col("rank"))).alias("category_rank"),
            F.max(F.coalesce("known", F.lit(False))).alias("reachable"),
        )
    )


def evaluate(sales, catalog, products, pairs, cutoff, window, model):
    # products et pairs : l'instantané du feature store à la coupure, rien d'autre.
    cases = cases_after(sales, cutoff)
    anchors = (cases.select("product_id").distinct().join(catalog.select("product_id", "category"), "product_id", "left")
               .withColumn("as_of", F.lit(cutoff)))
    recs = recommend(anchors, products, pairs, window, model).drop("as_of").cache()
    results = case_results(cases, recs, catalog, products).cache()
    found = {}
    for k in (K, K_REPORT):
        row = results.agg(
            F.count(F.lit(1)),
            F.count(F.when(F.col("hit_rank") <= k, True)),
            F.count(F.when(F.col("category_rank") <= k, True)),
            F.count(F.when(~F.col("reachable"), True)),
        ).first()
        shown = recs.where(F.col("rank") <= k).select("recommended_id").distinct().count()
        found[k] = {"cases": row[0], "hits": row[1], "category_hits": row[2], "unreachable": row[3], "recommended_products": shown}
    return found


def wilson(hits, n, z=1.96):
    # Intervalle de confiance à 95 % d'un taux ; reste juste pour des taux de quelques pour cent, contrairement à p ± 1,96 σ.
    if n == 0:
        return 0.0, 0.0
    p = hits / n
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, center - margin), min(1.0, center + margin)


def choose_window(hits):
    # La fenêtre de popularité se choisit à la première coupure seulement ; à égalité, la plus courte.
    return max(sorted(hits), key=lambda w: hits[w])


def evaluation_rows(found, window):
    rows = []
    for (cutoff, model, k), (known, m) in found.items():
        low, high = wilson(m["hits"], m["cases"])
        rows.append({
            "cutoff": cutoff, "test_end": months_later(cutoff, TEST_MONTHS), "model": model, "k": k, "window_days": window,
            **m, "hit_rate": m["hits"] / m["cases"] if m["cases"] else 0.0, "ci_low": low, "ci_high": high,
            "category_hit_rate": m["category_hits"] / m["cases"] if m["cases"] else 0.0,
            "known_products": known, "coverage": m["recommended_products"] / known if known else 0.0,
        })
    reference = {(r["cutoff"], r["k"]): r for r in rows if r["model"] == "popularite"}
    for r in rows:
        if r["model"] != "popularite":
            # Battre la popularité, c'est la battre sans recouvrement des intervalles : l'écart n'est pas dû au hasard.
            r["beats_popularity"] = r["ci_low"] > reference[(r["cutoff"], r["k"])]["ci_high"]
    adopted = {m: all(r["beats_popularity"] for r in rows if r["model"] == m and r["k"] == K) for m in CANDIDATES}
    served = next((m for m in CANDIDATES if adopted[m]), "popularite")
    for r in rows:
        r.setdefault("beats_popularity", None)
        r["adopted"] = adopted.get(r["model"])
        r["served"] = r["model"] == served
    return rows, served


def checks(evaluation, recommendations, catalog, last_products):
    per_cutoff = evaluation.groupBy("cutoff").agg(F.countDistinct("cases").alias("n")).where("n > 1").count()
    shrinking = evaluation.alias("a").join(evaluation.alias("b"), ["cutoff", "model"]).where(
        "a.k < b.k AND a.hits > b.hits").count()
    missing = evaluation.where("known_products = 0").count()
    expected_rows = (catalog.count() + 1) * K_REPORT
    itself = recommendations.where(F.col("product_id") == F.col("recommended_id")).count()
    twice = recommendations.count() - recommendations.select("product_id", "recommended_id").distinct().count()
    unknown = recommendations.join(last_products.select(F.col("product_id").alias("recommended_id")), "recommended_id",
                                   "left_anti").count()
    return [
        ("coupures présentes dans le feature store", missing, 0),
        ("même nombre de cas pour tous les modèles d'une coupure", per_cutoff, 0),
        ("hit@4 ≤ hit@10 pour chaque modèle", shrinking, 0),
        (f"{K_REPORT} recommandations par produit du catalogue et sans produit consulté", recommendations.count(), expected_rows),
        ("produits qui se recommandent eux-mêmes", itself, 0),
        ("produits recommandés deux fois au même produit", twice, 0),
        ("produits recommandés absents de l'instantané", unknown, 0),
    ]


def main():
    spark = spark_session("reco_olist")
    spark.sparkContext.setLogLevel("WARN")
    version = DeltaTable.forPath(spark, PRODUCTS_TABLE).history(1).first().version
    pairs_version = DeltaTable.forPath(spark, PAIRS_TABLE).history(1).first().version
    products = spark.read.format("delta").option("versionAsOf", version).load(PRODUCTS_TABLE)
    pairs = spark.read.format("delta").option("versionAsOf", pairs_version).load(PAIRS_TABLE)
    sales = spark.read.format("delta").load(f"{CURATED_ROOT}/sales")
    catalog = spark.read.format("delta").load(f"{CURATED_ROOT}/products").select("product_id", "category").cache()

    def snapshot(day):
        return products.where(F.col("as_of") == F.lit(day)).cache(), pairs.where(F.col("as_of") == F.lit(day))

    snaps = {cutoff: snapshot(cutoff) for cutoff in CUTOFFS}
    tried = {w: evaluate(sales, catalog, *snaps[CUTOFFS[0]], CUTOFFS[0], w, "popularite") for w in WINDOWS}
    window = choose_window({w: m[K]["hits"] for w, m in tried.items()})
    found = {}
    for cutoff, (snap, snap_pairs) in snaps.items():
        known = snap.count()
        for model in MODELS:
            if cutoff == CUTOFFS[0] and model == "popularite":
                m = tried[window]
            else:
                m = evaluate(sales, catalog, snap, snap_pairs, cutoff, window, model)
            for k in (K, K_REPORT):
                found[(cutoff, model, k)] = (known, m[k])
    rows, served = evaluation_rows(found, window)

    computed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    lineage = [F.lit(version).alias("features_version"), F.lit(pairs_version).alias("copurchase_version"),
               F.lit(computed_at).alias("computed_at")]
    last = products.agg(F.max("as_of")).first()[0]
    last_products, last_pairs = snapshot(last)
    anchors = (catalog.unionByName(spark.createDataFrame([(None, None)], "product_id string, category string"))
               .withColumn("as_of", F.lit(last)))
    built = {
        EVALUATION_TABLE: spark.createDataFrame(rows, EVALUATION_SCHEMA),
        RECOMMENDATIONS_TABLE: recommend(anchors, last_products, last_pairs, window, served)
        .withColumn("model", F.lit(served)).withColumn("window_days", F.lit(window)),
    }
    for path, df in built.items():
        (df.select("*", *lineage).coalesce(1).write.format("delta")
         .mode("overwrite").option("overwriteSchema", "true").save(path))
    evaluation = spark.read.format("delta").load(EVALUATION_TABLE)
    recommendations = spark.read.format("delta").load(RECOMMENDATIONS_TABLE)

    failed = 0
    for label, value, expected in checks(evaluation, recommendations, catalog, last_products):
        state = "OK" if value == expected else "ALERTE"
        failed += state == "ALERTE"
        print(f"reco {state} {label} valeur={value} attendu={expected}", flush=True)
    tried_line = ", ".join(f"{w} j {m[K]['hits']}/{m[K]['cases']}" for w, m in tried.items())
    print(f"reco fenêtre de popularité {window} j, choisie à la coupure {CUTOFFS[0]} (hit@{K} : {tried_line})", flush=True)
    for r in sorted(rows, key=lambda r: (r["k"], r["cutoff"], r["model"])):
        print(f"reco coupure={r['cutoff']} modele={r['model']} k={r['k']} cas={r['cases']} "
              f"hit={r['hit_rate']:.2%} [{r['ci_low']:.2%} ; {r['ci_high']:.2%}] categorie={r['category_hit_rate']:.2%} "
              f"couverture={r['coverage']:.2%} inatteignables={r['unreachable']} bat_popularite={r['beats_popularity']}",
              flush=True)
    adopted = [m for m in CANDIDATES if any(r["model"] == m and r["adopted"] for r in rows)]
    print(f"reco modèle servi={served} retenus={','.join(adopted) or 'aucun'} instantané={last} "
          f"tables={EVALUATION_TABLE},{RECOMMENDATIONS_TABLE}", flush=True)
    spark.stop()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
