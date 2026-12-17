"""Recalcule l'évaluation et les recommandations Olist depuis les CSV, en Python pur, et les compare aux tables du lake.

Lancé par validate.py dans l'image market-data (service reco-olist), avec les CSV montés sur /olist et data/validation
sur /validation. La lecture des CSV vient de la preuve du feature store (features/check.py), déjà comparée au lake.
Contre-épreuve : les fonctions du job, mais avec l'instantané du mois qui suit chaque coupure, c'est-à-dire un modèle
qui voit le début de la période de test. Résultat en JSON sur la dernière ligne.
"""
import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from features.check import first_days_after, load_source

# Règles réécrites ici volontairement : le recalcul ne réutilise rien du job qu'il contrôle.
CUTOFFS = (date(2018, 3, 1), date(2018, 6, 1))
WINDOWS = (30, 90, 365)
KS = (4, 10)
MODELS = ("popularite", "categorie", "cascade")
FLOATS = ("hit_rate", "ci_low", "ci_high", "category_hit_rate", "coverage")
EXACT = ("test_end", "window_days", "cases", "hits", "category_hits", "recommended_products", "known_products",
         "unreachable", "beats_popularity", "adopted", "served")


def plus_three_months(day):
    return date(day.year + (day.month + 2) // 12, (day.month + 2) % 12 + 1, 1)


def next_month(day):
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def snapshot(bought, lines, day):
    cut = datetime.combine(day, time())
    stats, baskets = {}, defaultdict(set)
    for o, p in lines:
        t = bought[o]
        if t >= cut:
            continue
        s = stats.setdefault(p, {"total": 0, **{w: 0 for w in WINDOWS}})
        s["total"] += 1
        for w in WINDOWS:
            s[w] += t >= cut - timedelta(days=w)
        baskets[o].add(p)
    pairs = defaultdict(Counter)
    for basket in baskets.values():
        for p in basket:
            for other in basket - {p}:
                pairs[p][other] += 1
    return stats, pairs


def recommender(stats, pairs, category, window):
    def order(p):
        return -stats[p][window], -stats[p]["total"], p

    popular = sorted((p for p in stats if stats[p][window] > 0), key=order)
    by_category = defaultdict(list)
    for p in popular:
        by_category[category[p]].append(p)

    def recommend(anchor, model, k=10):
        steps = []
        if model == "cascade":
            steps.append(("co_achat", sorted(pairs.get(anchor, {}), key=lambda o: (-pairs[anchor][o], *order(o)))))
        if model in ("cascade", "categorie") and category.get(anchor, "unknown") != "unknown":
            steps.append(("categorie", by_category[category[anchor]]))
        steps.append(("populaire", popular))
        out, seen = [], set()
        for reason, products in steps:
            for p in products:
                if p != anchor and p not in seen:
                    out.append((p, reason))
                    seen.add(p)
                    if len(out) == k:
                        return out
        return out

    return recommend


def cases_after(bought, lines, cutoff):
    start, end = datetime.combine(cutoff, time()), datetime.combine(plus_three_months(cutoff), time())
    baskets = defaultdict(set)
    for o, p in lines:
        if start <= bought[o] < end:
            baskets[o].add(p)
    return [(p, basket - {p}) for basket in baskets.values() if len(basket) > 1 for p in basket]


def wilson(hits, n):
    z = 1.96
    p = hits / n
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, center - margin), min(1.0, center + margin)


def measure(cases, recommend, model, category, stats):
    tops = {a: [p for p, _ in recommend(a, model)] for a in {a for a, _ in cases}}
    out = {}
    for k in KS:
        hits = sum(bool(set(tops[a][:k]) & targets) for a, targets in cases)
        same = sum(bool({category[p] for p in tops[a][:k]} & ({category[t] for t in targets} - {"unknown"}))
                   for a, targets in cases)
        shown = len({p for top in tops.values() for p in top[:k]})
        low, high = wilson(hits, len(cases))
        out[k] = {"cases": len(cases), "hits": hits, "hit_rate": hits / len(cases), "ci_low": low, "ci_high": high,
                  "category_hits": same, "category_hit_rate": same / len(cases), "recommended_products": shown,
                  "known_products": len(stats), "coverage": shown / len(stats),
                  "unreachable": sum(not (targets & stats.keys()) for _, targets in cases)}
    return out


def reference(category, bought, lines):
    snaps = {c: snapshot(bought, lines, c) for c in CUTOFFS}
    cases = {c: cases_after(bought, lines, c) for c in CUTOFFS}
    first = CUTOFFS[0]
    tried = {w: measure(cases[first], recommender(*snaps[first], category, w), "popularite", category, snaps[first][0])
             for w in WINDOWS}
    best = max(tried[w][4]["hits"] for w in WINDOWS)
    window = min(w for w in WINDOWS if tried[w][4]["hits"] == best)
    rows = {}
    for c in CUTOFFS:
        stats, pairs = snaps[c]
        recommend = recommender(stats, pairs, category, window)
        for model in MODELS:
            for k, m in measure(cases[c], recommend, model, category, stats).items():
                rows[(c.isoformat(), model, k)] = {**m, "test_end": plus_three_months(c).isoformat(), "window_days": window}
    for (c, model, k), r in rows.items():
        base = rows[(c, "popularite", k)]
        r["beats_popularity"] = None if model == "popularite" else r["ci_low"] > base["ci_high"]
    adopted = {m: all(rows[(c.isoformat(), m, 4)]["beats_popularity"] for c in CUTOFFS) for m in ("cascade", "categorie")}
    served = "cascade" if adopted["cascade"] else "categorie" if adopted["categorie"] else "popularite"
    for (c, model, k), r in rows.items():
        r["adopted"] = adopted.get(model)
        r["served"] = model == served
    last = first_days_after(min(bought.values()), max(bought[o] for o, _ in lines))[-1]
    recommend = recommender(*snapshot(bought, lines, last), category, window)
    served_lists = {}
    for anchor in [*category, None]:
        for rank, (p, reason) in enumerate(recommend(anchor, served), start=1):
            served_lists[(anchor, rank)] = (p, reason)
    return {"window": window, "tried": {w: tried[w][4]["hits"] for w in WINDOWS}, "rows": rows, "served": served,
            "last": last, "lists": served_lists, "cases": {c.isoformat(): len(v) for c, v in cases.items()}}


def compare_rows(expected, found):
    missing = sorted(set(expected) - set(found))
    extra = sorted(set(found) - set(expected))
    different = []
    for key in sorted(set(expected) & set(found)):
        e, f = expected[key], found[key]
        gaps = [c for c in EXACT if e[c] != f[c]] + [c for c in FLOATS if abs(e[c] - f[c]) > 1e-9]
        if gaps:
            different.append({"cle": key, "colonnes": gaps, "attendu": {c: e[c] for c in gaps}, "obtenu": {c: f[c] for c in gaps}})
    return {"attendues": len(expected), "lake": len(found), "absentes": len(missing), "en_trop": len(extra),
            "differentes": len(different), "exemples_absentes": missing[:5], "exemples_en_trop": extra[:5],
            "exemples_differentes": different[:5]}


def compare_lists(expected, found):
    missing = sorted(set(expected) - set(found), key=str)
    extra = sorted(set(found) - set(expected), key=str)
    different = sorted((k for k in set(expected) & set(found) if expected[k] != found[k]), key=str)
    return {"attendues": len(expected), "lake": len(found), "absentes": len(missing), "en_trop": len(extra),
            "differentes": len(different), "exemples_absentes": missing[:5], "exemples_en_trop": extra[:5],
            "exemples_differentes": [{"cle": k, "attendu": expected[k], "obtenu": found[k]} for k in different[:5]]}


def as_rows(df):
    out = {}
    for r in df.toLocalIterator():
        d = r.asDict()
        d["test_end"] = d["test_end"].isoformat()
        out[(d["cutoff"].isoformat(), d["model"], d["k"])] = d
    return out


def main():
    from pyspark.sql import functions as F

    from curate_olist import CURATED_ROOT
    from features_olist import PAIRS_TABLE, PRODUCTS_TABLE
    from reco_olist import EVALUATION_TABLE, K, RECOMMENDATIONS_TABLE, evaluate
    from spark import spark_session

    category, bought, lines = load_source()
    ref = reference(category, bought, lines)

    spark = spark_session("validate_reco")
    spark.sparkContext.setLogLevel("ERROR")
    evaluation = spark.read.format("delta").load(EVALUATION_TABLE)
    lake_rows = as_rows(evaluation)
    recs = spark.read.format("delta").load(RECOMMENDATIONS_TABLE)
    lake_lists = {(r.product_id, r.rank): (r.recommended_id, r.reason) for r in recs.toLocalIterator()}
    served = {(r.model, r.window_days, r.as_of.isoformat()) for r in recs.select("model", "window_days", "as_of").distinct().collect()}

    sales = spark.read.format("delta").load(f"{CURATED_ROOT}/sales")
    catalog = spark.read.format("delta").load(f"{CURATED_ROOT}/products").select("product_id", "category")
    products = spark.read.format("delta").load(PRODUCTS_TABLE)
    pairs = spark.read.format("delta").load(PAIRS_TABLE)
    leaked = {}
    for c in CUTOFFS:
        later = F.lit(next_month(c))
        snap = products.where(F.col("as_of") == later).withColumn("as_of", F.lit(c))
        snap_pairs = pairs.where(F.col("as_of") == later).withColumn("as_of", F.lit(c))
        known = snap.count()
        for model in ("popularite", "cascade"):
            m = evaluate(sales, catalog, snap, snap_pairs, c, ref["window"], model)
            for k in KS:
                low, high = wilson(m[k]["hits"], m[k]["cases"])
                leaked[(c.isoformat(), model, k)] = {
                    **ref["rows"][(c.isoformat(), model, k)], **m[k], "hit_rate": m[k]["hits"] / m[k]["cases"],
                    "ci_low": low, "ci_high": high, "category_hit_rate": m[k]["category_hits"] / m[k]["cases"],
                    "known_products": known, "coverage": m[k]["recommended_products"] / known}
    spark.stop()

    honest = {k: v for k, v in ref["rows"].items() if k in leaked}
    example = min(a for (a, rank), (_, reason) in ref["lists"].items() if a and rank == 1 and reason == "co_achat")
    result = {
        "fenetre": ref["window"], "fenetres_essayees": ref["tried"], "cas": ref["cases"],
        "modele_servi": ref["served"], "servi_lake": sorted(served),
        "instantane": ref["last"].isoformat(),
        "evaluation": compare_rows(ref["rows"], lake_rows),
        "recommandations": compare_lists(ref["lists"], lake_lists),
        "contre_epreuve": compare_rows(honest, leaked),
        "gonflement": {f"{c} {m}": {"honnete": honest[(c, m, K)]["hit_rate"], "fuite": leaked[(c, m, K)]["hit_rate"]}
                       for c, m, k in leaked if k == K},
        "resultats": {f"{c} {m} k={k}": {x: r[x] for x in ("cases", "hits", "hit_rate", "ci_low", "ci_high",
                                                            "category_hit_rate", "coverage", "unreachable",
                                                            "beats_popularity")}
                      for (c, m, k), r in sorted(ref["rows"].items())},
        "exemple": {"produit": example, "categorie": category[example],
                    "recommandations": [(*ref["lists"][(example, r)], category[ref["lists"][(example, r)][0]])
                                        for r in range(1, 11)]},
    }
    print(json.dumps(result, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
