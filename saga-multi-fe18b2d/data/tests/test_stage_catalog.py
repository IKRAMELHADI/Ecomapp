import json

import pytest

from load_catalog import SOURCE_FILE, describe
from spark import spark_session
from stage_catalog import read_products, split


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-stage-catalog")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def product(**changes):
    fields = {"product_id": 1001, "sku": "AQS-MOU-001", "name": "Mousseur", "category": "robinetterie",
              "price_cents": 790, "currency": "EUR", "status": "active", "description": "Limite le débit",
              "attributes": {"debit_l_min": 6, "finition": "Chromé"}, "images": []}
    fields.update(changes)
    # None retire le champ de la fiche.
    return {k: v for k, v in fields.items() if v is not None}


def staged(spark, tmp_path, products):
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps({"source": "test", "products": products}), encoding="utf-8")
    good, quarantine = split(read_products(spark, str(path)))
    return [r.asDict() for r in good.collect()], [r.asDict() for r in quarantine.collect()]


def test_valid_products_are_typed_and_kept(spark, tmp_path):
    bare = product(product_id=1002, status="inactive", sku=None, description=None, attributes=None)
    good, quarantine = staged(spark, tmp_path, [product(), bare])

    assert quarantine == []
    assert sorted(good, key=lambda r: r["product_id"]) == [
        {"product_id": 1001, "sku": "AQS-MOU-001", "name": "Mousseur", "category": "robinetterie", "price_cents": 790,
         "currency": "EUR", "status": "active", "description": "Limite le débit",
         "attributes": '{"debit_l_min":6,"finition":"Chromé"}'},
        {"product_id": 1002, "sku": None, "name": "Mousseur", "category": "robinetterie", "price_cents": 790,
         "currency": "EUR", "status": "inactive", "description": None, "attributes": None},
    ]


@pytest.mark.parametrize("changes, motif", [
    ({"product_id": None}, "champ obligatoire absent : product_id"),
    ({"category": " "}, "champ obligatoire absent : category"),
    ({"price_cents": None}, "champ obligatoire absent : price_cents"),
    ({"product_id": "abc"}, "product_id n'est pas un entier positif"),
    ({"price_cents": 7.9}, "price_cents n'est pas un entier positif en centimes"),
    ({"price_cents": -790}, "price_cents n'est pas un entier positif en centimes"),
    ({"price_cents": 0}, "price_cents n'est pas un entier positif en centimes"),
    ({"status": "deleted"}, "statut inconnu"),
])
def test_each_defect_goes_to_quarantine_with_its_reason(spark, tmp_path, changes, motif):
    good, quarantine = staged(spark, tmp_path, [product(product_id=1002), product(**changes)])

    assert [r["product_id"] for r in good] == [1002]
    assert [r["motif"] for r in quarantine] == [motif]


def test_quarantine_keeps_the_original_value(spark, tmp_path):
    _, quarantine = staged(spark, tmp_path, [product(price_cents=7.9)])

    assert quarantine[0]["price_cents"] == "7.9"


def test_a_repeated_id_sends_every_copy_to_quarantine(spark, tmp_path):
    good, quarantine = staged(spark, tmp_path, [product(), product(price_cents=990), product(product_id=1002)])

    assert [r["product_id"] for r in good] == [1002]
    assert [(r["product_id"], r["motif"]) for r in quarantine] == [("1001", "product_id en double")] * 2


def test_read_products_are_all_kept_or_quarantined(spark, tmp_path):
    products = [product(product_id=n) for n in range(1001, 1011)] + [product(product_id="x"),
                                                                     product(product_id=1011, status=None)]

    good, quarantine = staged(spark, tmp_path, products)

    assert (len(good), len(quarantine)) == (10, 2)


def test_the_seed_catalog_passes_whole(spark):
    raw = read_products(spark, str(SOURCE_FILE))
    good, quarantine = split(raw)

    assert quarantine.count() == 0
    assert good.count() == good.select("product_id").distinct().count() == describe(SOURCE_FILE.read_bytes(), SOURCE_FILE.name)["enregistrements"]


def test_the_seed_descriptions_and_attributes_reach_staging_unchanged(spark):
    source = {p["product_id"]: p for p in json.loads(SOURCE_FILE.read_text(encoding="utf-8"))["products"]}
    good, _ = split(read_products(spark, str(SOURCE_FILE)))

    for r in good.collect():
        assert r.description == source[r.product_id]["description"]
        assert json.loads(r.attributes) == source[r.product_id]["attributes"]
        # Même texte que la référence de la preuve curated-events.
        assert r.attributes == json.dumps(source[r.product_id]["attributes"], ensure_ascii=False, separators=(",", ":"))
