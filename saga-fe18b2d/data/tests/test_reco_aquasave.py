from datetime import date, datetime

import pytest
from pyspark.sql import functions as F

from reco_aquasave import (
    checks, embed, nearest, product_features, product_text, recommendations, same_category_rates, similarities,
)
from spark import spark_session

PRODUCTS = ("product_id string, sku string, name string, category string, price_cents long, currency string, "
            "status string, description string, attributes string")
ORDERS = "order_id string, status string, outcome_at timestamp, currency string"
ITEMS = "order_id string, product_id string, quantity long, line_cents long"
FEATURES = ("as_of date, product_id long, category string, avg_price_cents long, currency string, orders_30d long, "
            "orders_90d long, orders_365d long, orders_total long")
PAIRS = "as_of date, product_id long, other_product_id long, similarity double"
D = date(2026, 12, 17)


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-reco-aquasave")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def test_text_joins_name_description_and_attributes_without_the_category():
    text = product_text("Mousseur 6 L/min", "Limite le débit.", '{"flow_rate_l_min":6,"finish":"Chrome"}')

    assert text == "Mousseur 6 L/min. Limite le débit. flow rate l min : 6. finish : Chrome"
    assert product_text("Mousseur", None, None) == "Mousseur"


def test_similarity_is_the_cosine_of_every_ordered_pair():
    found = {(a, b): s for a, b, s in similarities({1: [1.0, 0.0], 2: [10.0, 0.0], 3: [0.0, 2.0], 4: [1.0, 1.0]})}

    assert len(found) == 12 and all(a != b for a, b in found)
    assert found[(1, 2)] == pytest.approx(1.0) and found[(1, 3)] == pytest.approx(0.0)
    assert found[(1, 4)] == found[(4, 1)] == pytest.approx(2 ** -0.5)


def test_nearest_keeps_the_closest_active_products(spark):
    rows = [(1, 2, 0.5), (1, 3, 0.5), (1, 4, 0.4), (1, 9, 0.99), (9, 1, 0.99), (9, 4, 0.1)]
    pairs = spark.createDataFrame([(D, a, b, s) for a, b, s in rows], PAIRS)
    active = spark.createDataFrame([(p,) for p in (1, 2, 3, 4)], "product_id long")

    found = {(r.product_id, r.other_product_id) for r in nearest(pairs, active, k=2).collect()}

    # 9 est inactif : il garde ses voisins mais n'est celui de personne ; à similarité égale, le plus petit identifiant.
    assert found == {(1, 2), (1, 3), (9, 1), (9, 4)}
    assert {r.other_product_id for r in nearest(pairs, active, k=1).where("product_id = 1").collect()} == {2}


def test_features_count_confirmed_orders_strictly_before_the_snapshot(spark):
    products = spark.createDataFrame([
        ("1001", "S1", "Mousseur", "robinetterie", 790, "EUR", "active", None, None),
        ("1002", "S2", "Embout", "robinetterie", 1290, "EUR", "active", None, None),
        ("1003", "S3", "Douchette", "douche", 2490, "EUR", "inactive", None, None),
    ], PRODUCTS)
    orders = spark.createDataFrame([
        ("o1", "confirmee", datetime(2026, 12, 16, 10), "EUR"),
        ("o2", "confirmee", datetime(2026, 12, 16, 23, 59, 59), "EUR"),
        ("o3", "paiement_refuse", datetime(2026, 12, 16, 10), "EUR"),
        ("o4", "confirmee", datetime(2026, 12, 17), "EUR"),
        ("o5", "confirmee", datetime(2026, 10, 1), "EUR"),
        ("o6", "confirmee", datetime(2026, 12, 16, 10), "USD"),
        ("o7", "confirmee", datetime(2025, 11, 1), "EUR"),
    ], ORDERS)
    items = spark.createDataFrame([
        ("o1", "1001", 2, 1580), ("o1", "1002", 1, 1200), ("o2", "1001", 1, 790), ("o3", "1001", 5, 3950),
        ("o4", "1001", 1, 790), ("o5", "1002", 1, 1300), ("o6", "1002", 1, 1290), ("o7", "1001", 1, 700),
    ], ITEMS)

    found = {r.product_id: r.asDict() for r in product_features(products, orders, items, D).collect()}

    # Refus, commande du jour de l'instantané et autre devise ne comptent pas ; 767,5 s'arrondit à 768.
    assert found[1001] == {"as_of": D, "product_id": 1001, "category": "robinetterie", "avg_price_cents": 768,
                           "currency": "EUR", "orders_30d": 2, "orders_90d": 2, "orders_365d": 2, "orders_total": 3}
    assert found[1002] == {"as_of": D, "product_id": 1002, "category": "robinetterie", "avg_price_cents": 1250,
                           "currency": "EUR", "orders_30d": 1, "orders_90d": 2, "orders_365d": 2, "orders_total": 2}
    # Jamais vendu : présent, à zéro, au prix du catalogue.
    assert found[1003] == {"as_of": D, "product_id": 1003, "category": "douche", "avg_price_cents": 2490,
                           "currency": "EUR", "orders_30d": 0, "orders_90d": 0, "orders_365d": 0, "orders_total": 0}


@pytest.fixture(scope="module")
def features(spark):
    # (produit, catégorie, commandes) : 4 n'a jamais été vendu, 6 est le plus vendu mais inactif.
    rows = [(1, "robinetterie", 5), (2, "robinetterie", 3), (3, "douche", 9), (4, "douche", 0), (5, "jardin", 1),
            (6, "robinetterie", 50)]
    return spark.createDataFrame([(D, p, c, 790, "EUR", n, n, n, n) for p, c, n in rows], FEATURES)


@pytest.fixture(scope="module")
def catalog(spark):
    return spark.createDataFrame([(p, "inactive" if p == 6 else "active") for p in range(1, 7)],
                                 "product_id long, status string")


@pytest.fixture(scope="module")
def pairs(spark):
    rows = [(1, 6, 0.95), (1, 4, 0.9), (1, 5, 0.2), (1, 2, 0.1), (1, 3, 0.05), (6, 1, 0.95), (6, 2, 0.3)]
    return spark.createDataFrame([(D, a, b, s) for a, b, s in rows], PAIRS)


def lists(df):
    out = {}
    for r in df.orderBy("product_id", "rank").collect():
        out.setdefault(r.product_id, []).append((r.recommended_id, r.reason, r.similarity))
    return out


def test_cascade_takes_similar_then_category_then_popular(features, catalog, pairs):
    found = lists(recommendations(features, catalog, pairs, k=1))

    # 4, jamais vendu, n'est proposé que par sa fiche ; 6, inactif, n'est proposé nulle part.
    assert found[1] == [(4, "similaire", 0.9), (2, "categorie", None), (3, "populaire", None), (5, "populaire", None)]
    # Un produit inactif garde sa liste : sa fiche peut encore être consultée.
    assert found[6] == [(1, "similaire", 0.95), (2, "categorie", None), (3, "populaire", None), (5, "populaire", None)]


def test_a_visitor_without_product_gets_the_popular_products(features, catalog, pairs):
    found = lists(recommendations(features, catalog, pairs, k=1))

    assert found[None] == [(3, "populaire", None), (1, "populaire", None), (2, "populaire", None), (5, "populaire", None)]


def test_lists_carry_the_model_and_its_window(features, catalog, pairs):
    row = recommendations(features, catalog, pairs, k=1).first()

    assert (row.as_of, row.model, row.window_days) == (D, "similarite", 365)
    assert row.embedding_model == "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


def test_checks_pass_on_the_lists_and_see_a_missing_neighbour_or_an_inactive_product(spark, features, catalog):
    rows = [(a, b, 1.0 / (1 + abs(a - b))) for a in range(1, 7) for b in range(1, 7) if a != b]
    every = spark.createDataFrame([(D, a, b, s) for a, b, s in rows], PAIRS)
    vectors = spark.createDataFrame([(p,) for p in range(1, 7)], "product_id long")
    good = recommendations(features, catalog, every, k=2).cache()

    assert all(value == expected for _, value, expected in checks(features, vectors, good, catalog, k=2))

    def failed(found):
        return {label for label, value, expected in found if value != expected}

    lost = good.where("NOT (product_id = 1 AND reason = 'similaire' AND rank = 1)")
    inactive = good.unionByName(
        good.where("product_id = 1 AND reason = 'populaire'").withColumn("recommended_id", F.lit(6).cast("long")))
    assert failed(checks(features, vectors, lost, catalog, k=2)) == {"produits sans leurs 2 voisins actifs"}
    assert failed(checks(features, vectors, inactive, catalog, k=2)) == {
        "produits recommandés inactifs ou absents du catalogue"}
    assert failed(checks(features, vectors.where("product_id < 6"), good, catalog, k=2)) == {
        "produits avec vecteur = produits du catalogue"}


def test_same_category_rate_is_compared_with_a_random_draw():
    categories = {1: "a", 2: "a", 3: "b", 4: "b"}

    rate, chance = same_category_rates([(1, 2), (1, 3), (2, 1), (2, 3)], categories, [1, 2, 3, 4])

    assert (rate, chance) == (0.5, pytest.approx(1 / 3))


def test_the_model_of_the_image_loads_without_network_and_ranks_close_texts_first():
    vectors = embed(["Détecteur de fuite sonore autonome", "Détecteur de fuite connecté", "Tuyau poreux d'arrosage"])
    found = {(a, b): s for a, b, s in similarities(dict(enumerate(vectors)))}

    assert [len(v) for v in vectors] == [384] * 3
    assert found[(0, 1)] > found[(0, 2)]
