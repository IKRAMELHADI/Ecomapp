from datetime import date, datetime

import pytest
from pyspark.sql import functions as F

from reco_olist import (
    EVALUATION_SCHEMA, case_results, cases_after, checks, choose_window, evaluate, evaluation_rows, months_later,
    recommend, wilson,
)
from spark import spark_session

PRODUCTS = "as_of date, product_id string, category string, orders_30d long, orders_90d long, orders_365d long, orders_total long"
PAIRS = "as_of date, product_id string, other_product_id string, orders long"
SALES = "order_id string, product_id string, category string, price_cents long, order_purchase_ts timestamp, is_sale boolean"
D = date(2018, 6, 1)


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-reco")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


@pytest.fixture(scope="module")
def products(spark):
    # Popularité sur 90 jours : d 10, a 5, puis c, b et h à 3 (c a le plus gros total, b passe avant h par son identifiant).
    # e n'a rien vendu depuis 90 jours ; f et i n'ont pas de catégorie.
    return spark.createDataFrame([
        (D, "a", "garden", 1, 5, 9, 9),
        (D, "b", "garden", 1, 3, 3, 3),
        (D, "c", "garden", 1, 3, 7, 7),
        (D, "h", "garden", 1, 3, 3, 3),
        (D, "d", "toys", 1, 10, 10, 10),
        (D, "e", "toys", 0, 0, 4, 4),
        (D, "g", "toys", 1, 1, 1, 1),
        (D, "f", "unknown", 1, 2, 2, 2),
        (D, "i", "unknown", 1, 1, 1, 1),
    ], PRODUCTS)


@pytest.fixture(scope="module")
def pairs(spark):
    rows = [("a", "e", 2), ("a", "b", 1), ("a", "g", 1)]
    return spark.createDataFrame([(D, p, o, n) for p, o, n in rows] + [(D, o, p, n) for p, o, n in rows], PAIRS)


@pytest.fixture(scope="module")
def catalog(spark):
    return spark.createDataFrame([
        ("a", "garden"), ("b", "garden"), ("c", "garden"), ("h", "garden"), ("z", "garden"),
        ("d", "toys"), ("e", "toys"), ("g", "toys"), ("f", "unknown"), ("i", "unknown"),
    ], "product_id string, category string")


def lists(spark, products, pairs, model, anchors, k=4):
    df = spark.createDataFrame([(D, p, c) for p, c in anchors], "as_of date, product_id string, category string")
    rows = recommend(df, products, pairs, 90, model, k).orderBy("product_id", "rank").collect()
    out = {}
    for r in rows:
        out.setdefault(r.product_id, []).append((r.recommended_id, r.reason))
    return out


def test_cascade_takes_copurchase_then_category_then_popular(spark, products, pairs):
    found = lists(spark, products, pairs, "cascade", [("a", "garden")], k=5)

    assert found["a"] == [("e", "co_achat"), ("b", "co_achat"), ("g", "co_achat"), ("c", "categorie"), ("h", "categorie")]


def test_category_ranks_by_popularity_then_total_then_id_and_skips_idle_products(spark, products, pairs):
    found = lists(spark, products, pairs, "categorie", [("a", "garden"), ("g", "toys")])

    assert found["a"] == [("c", "categorie"), ("b", "categorie"), ("h", "categorie"), ("d", "populaire")]
    assert found["g"] == [("d", "categorie"), ("a", "populaire"), ("c", "populaire"), ("b", "populaire")]


def test_unknown_category_and_visitor_without_product_get_popular_products(spark, products, pairs):
    found = lists(spark, products, pairs, "cascade", [("f", "unknown"), (None, None)])

    assert found["f"] == [("d", "populaire"), ("a", "populaire"), ("c", "populaire"), ("b", "populaire")]
    assert found[None] == found["f"]


def test_popularity_never_proposes_the_product_itself(spark, products, pairs):
    found = lists(spark, products, pairs, "popularite", [("d", "toys"), ("a", "garden")])

    assert [p for p, _ in found["d"]] == ["a", "c", "b", "h"]
    assert [p for p, _ in found["a"]] == ["d", "c", "b", "h"]


def test_cases_cover_three_months_after_the_cutoff_and_multi_product_orders(spark):
    sales = spark.createDataFrame([
        ("o1", "a", "garden", 100, datetime(2018, 6, 1, 0, 0, 0), True),
        ("o1", "b", "garden", 100, datetime(2018, 6, 1, 0, 0, 0), True),
        ("o2", "a", "garden", 100, datetime(2018, 8, 31, 23, 59, 59), True),
        ("o2", "c", "garden", 100, datetime(2018, 8, 31, 23, 59, 59), True),
        ("o2", "c", "garden", 100, datetime(2018, 8, 31, 23, 59, 59), True),
        ("o3", "a", "garden", 100, datetime(2018, 9, 1, 0, 0, 0), True),
        ("o3", "b", "garden", 100, datetime(2018, 9, 1, 0, 0, 0), True),
        ("o4", "a", "garden", 100, datetime(2018, 5, 31, 23, 59, 59), True),
        ("o4", "b", "garden", 100, datetime(2018, 5, 31, 23, 59, 59), True),
        ("o5", "a", "garden", 100, datetime(2018, 7, 1), True),
        ("o6", "a", "garden", 100, datetime(2018, 7, 1), False),
        ("o6", "b", "garden", 100, datetime(2018, 7, 1), False),
    ], SALES)

    found = {(r.order_id, r.product_id, r.target_id) for r in cases_after(sales, D).collect()}

    assert found == {("o1", "a", "b"), ("o1", "b", "a"), ("o2", "a", "c"), ("o2", "c", "a")}


def test_case_results_give_best_hit_category_hit_and_reachability(spark, catalog):
    cases = spark.createDataFrame([("o1", "a", "b"), ("o1", "a", "z"), ("o2", "b", "z"), ("o2", "b", "i")],
                                  "order_id string, product_id string, target_id string")
    recs = spark.createDataFrame([("a", 1, "c"), ("a", 2, "d"), ("a", 3, "b"), ("b", 1, "d"), ("b", 2, "f")],
                                 "product_id string, rank int, recommended_id string")
    known = spark.createDataFrame([("a",), ("b",), ("c",), ("d",)], "product_id string")

    found = {(r.order_id, r.product_id): (r.hit_rank, r.category_rank, r.reachable)
             for r in case_results(cases, recs, catalog, known).collect()}

    assert found == {("o1", "a"): (3, 1, True), ("o2", "b"): (None, None, False)}


def test_evaluate_counts_hits_and_unreachable_cases(spark, products, pairs, catalog):
    sales = spark.createDataFrame([
        ("t1", "a", "garden", 100, datetime(2018, 6, 10), True),
        ("t1", "e", "toys", 100, datetime(2018, 6, 10), True),
        ("t2", "z", "garden", 100, datetime(2018, 7, 10), True),
        ("t2", "b", "garden", 100, datetime(2018, 7, 10), True),
        ("t3", "g", "toys", 100, datetime(2018, 8, 10), True),
        ("t3", "i", "unknown", 100, datetime(2018, 8, 10), True),
    ], SALES)

    cascade = evaluate(sales, catalog, products, pairs, D, 90, "cascade")
    popular = evaluate(sales, catalog, products, pairs, D, 90, "popularite")

    # t3 : chaque produit trouve l'autre au 7e rang, donc à 10 produits mais pas à 4.
    assert {k: (m["cases"], m["hits"], m["category_hits"], m["unreachable"]) for k, m in cascade.items()} == {
        4: (6, 3, 5, 1), 10: (6, 5, 5, 1)}
    assert (popular[4]["hits"], popular[10]["hits"], popular[4]["unreachable"]) == (2, 4, 1)
    assert popular[4]["recommended_products"] == 5


def test_wilson_interval_matches_known_values():
    assert wilson(5, 10) == pytest.approx((0.2366, 0.7634), abs=1e-4)
    assert wilson(0, 10) == pytest.approx((0.0, 0.2775), abs=1e-4)
    assert wilson(0, 0) == (0.0, 0.0)


def test_window_is_the_best_at_first_cutoff_and_the_shortest_on_ties():
    assert choose_window({30: 5, 90: 7, 365: 7}) == 90
    assert choose_window({30: 7, 90: 7, 365: 1}) == 30


def test_months_later_crosses_the_year():
    assert months_later(date(2018, 3, 1), 3) == date(2018, 6, 1)
    assert months_later(date(2018, 11, 1), 3) == date(2019, 2, 1)


def metrics(cases, hits):
    return {"cases": cases, "hits": hits, "category_hits": hits, "unreachable": 0, "recommended_products": 4}


def test_candidate_is_adopted_only_if_its_interval_beats_popularity_at_both_cutoffs():
    march, june = date(2018, 3, 1), date(2018, 6, 1)
    hits = {
        (march, "popularite"): 10, (march, "categorie"): 50, (march, "cascade"): 100,
        # À la seconde coupure, la catégorie fait mieux que la popularité, mais les intervalles se recouvrent.
        (june, "popularite"): 10, (june, "categorie"): 16, (june, "cascade"): 80,
    }
    found = {(c, m, k): (100, metrics(1000, h)) for (c, m), h in hits.items() for k in (4, 10)}

    rows, served = evaluation_rows(found, 90)
    beats = {(r["cutoff"], r["model"]): r["beats_popularity"] for r in rows if r["k"] == 4}

    assert served == "cascade"
    assert beats == {(march, "popularite"): None, (march, "categorie"): True, (march, "cascade"): True,
                     (june, "popularite"): None, (june, "categorie"): False, (june, "cascade"): True}
    assert {r["model"]: r["adopted"] for r in rows} == {"popularite": None, "categorie": False, "cascade": True}
    assert {r["model"] for r in rows if r["served"]} == {"cascade"}


def test_popularity_is_served_when_no_candidate_is_adopted():
    found = {(date(2018, 3, 1), m, k): (100, metrics(1000, 10)) for m in ("popularite", "categorie", "cascade") for k in (4, 10)}

    assert evaluation_rows(found, 90)[1] == "popularite"


def test_checks_flag_a_product_recommended_to_itself(spark, products, pairs, catalog):
    found = {(D, m, k): (9, metrics(4, 2)) for m in ("popularite", "categorie", "cascade") for k in (4, 10)}
    evaluation = spark.createDataFrame(evaluation_rows(found, 90)[0], EVALUATION_SCHEMA)
    anchors = catalog.unionByName(spark.createDataFrame([(None, None)], "product_id string, category string"))
    recs = recommend(anchors.selectExpr("DATE'2018-06-01' AS as_of", "*"), products, pairs, 90, "cascade", 10)
    wrong = recs.where("product_id = 'a' AND rank = 1").withColumn("recommended_id", F.col("product_id"))

    ok = {label: value for label, value, _ in checks(evaluation, recs, catalog, products)}
    bad = {label: value for label, value, _ in checks(evaluation, recs.unionByName(wrong), catalog, products)}

    assert ok["produits qui se recommandent eux-mêmes"] == ok["produits recommandés deux fois au même produit"] == 0
    assert ok["produits recommandés absents de l'instantané"] == ok["hit@4 ≤ hit@10 pour chaque modèle"] == 0
    assert bad["produits qui se recommandent eux-mêmes"] == 1
