import csv
import json
from datetime import date, datetime

import pytest
from delta.tables import DeltaTable
from pyspark.sql import functions as F

from spark import spark_session
from stage_olist import (
    TABLES,
    geolocation,
    latest_files,
    order_items,
    orders,
    payments,
    pseudonym,
    read_csv,
    reviews,
    stage_table,
)

SECRET = "k" * 32
INGESTED = datetime(2026, 12, 1, 13, 4, 9)


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-olist")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def h(n):
    return f"{n:032x}"


def spec(name):
    return next(s for s in TABLES if s["name"] == name)


def frame(spark, columns, rows):
    df = spark.createDataFrame(rows, ", ".join(f"{c} string" for c in columns))
    return df.withColumn("record", F.to_json(F.struct(*columns)))


def write_csv(tmp_path, name, header, rows):
    path = tmp_path / name
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)
    return str(path)


def ids(spark, column, values):
    return spark.createDataFrame([(v,) for v in values], f"{column} string")


def test_pseudonym_is_stable_and_depends_on_the_key():
    assert pseudonym("861eff4711a542e4b93843c6dd7febb0", SECRET) == pseudonym("861eff4711a542e4b93843c6dd7febb0", SECRET)
    assert pseudonym("861eff4711a542e4b93843c6dd7febb0", SECRET) != pseudonym("861eff4711a542e4b93843c6dd7febb0", "x" * 32)
    assert len(pseudonym("861eff4711a542e4b93843c6dd7febb0", SECRET)) == 64
    assert pseudonym(None, SECRET) is None


def test_latest_files_takes_the_newest_folder_per_file():
    first = {"fichiers": [{"fichier": "a.csv", "enregistrements": 1}, {"fichier": "b.csv", "enregistrements": 2}]}
    second = {"fichiers": [{"fichier": "a.csv", "enregistrements": 3}]}
    found = [("olist/ingestion_ts=20261202T080000Z", second), ("olist/ingestion_ts=20261201T130409Z", first)]

    assert latest_files(found) == {
        "a.csv": ("olist/ingestion_ts=20261202T080000Z", 3),
        "b.csv": ("olist/ingestion_ts=20261201T130409Z", 2),
    }


def test_read_csv_handles_bom_multiline_and_blanks(spark, tmp_path):
    path = tmp_path / "reviews.csv"
    path.write_bytes(
        "﻿review_id,review_comment_message,review_answer_timestamp\r\n"
        'r1,"Recebi bem antes\r\ndo prazo",2018-01-18 21:46:59\r\n'
        'r2,"",2018-01-19 10:00:00\r\n'
        "r3,  ,2018-01-20 10:00:00\r\n"
        'r4,"\r\n\r\n",2018-01-21 10:00:00\r\n'.encode("utf-8")
    )

    rows = read_csv(spark, str(path)).orderBy("review_id").collect()

    assert list(rows[0].asDict()) == ["review_id", "review_comment_message", "review_answer_timestamp"]
    # Spark normalise le retour à la ligne dans le texte ; le fichier exact reste en zone raw.
    assert [r.review_comment_message for r in rows] == ["Recebi bem antes\ndo prazo", None, None, None]
    assert rows[0].review_answer_timestamp == "2018-01-18 21:46:59"


def test_dates_are_converted_from_sao_paulo_to_utc(spark):
    columns = ["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_approved_at",
               "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"]
    rows = [
        (h(1), h(9), "shipped", "2017-01-15 12:00:00", None, None, None, "2017-02-01 00:00:00"),
        (h(2), h(9), "shipped", "2017-07-15 12:00:00", None, None, None, "2017-07-20 00:00:00"),
        (h(3), h(9), "shipped", "2017-02-30 12:00:00", None, None, None, "2017-07-20 00:00:00"),
    ]

    result = {r.order_id: r for r in orders(frame(spark, columns, rows)).collect()}

    # Heure d'été en janvier (UTC-2), heure normale en juillet (UTC-3).
    assert result[h(1)].order_purchase_ts == datetime(2017, 1, 15, 14, 0)
    assert result[h(2)].order_purchase_ts == datetime(2017, 7, 15, 15, 0)
    assert result[h(2)].order_estimated_delivery_date == date(2017, 7, 20)
    assert result[h(1)].errors == [] and result[h(2)].errors == []
    assert result[h(3)].errors == ["order_purchase_timestamp illisible"]


def test_order_dates_out_of_order_are_flagged_not_rejected(spark):
    columns = ["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_approved_at",
               "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"]
    estimated = "2018-03-01 00:00:00"
    rows = [
        (h(1), h(9), "delivered", "2018-02-10 10:00:00", "2018-02-10 11:00:00", "2018-02-12 10:00:00", "2018-02-15 10:00:00", estimated),
        (h(2), h(9), "delivered", "2018-02-10 10:00:00", None, "2018-02-09 10:00:00", None, estimated),
        (h(3), h(9), "canceled", "2018-02-10 10:00:00", None, "2018-02-12 10:00:00", "2018-02-11 10:00:00", estimated),
        (h(4), h(9), "lost", "2018-02-10 10:00:00", None, None, None, estimated),
        ("ABC", None, "delivered", None, None, None, None, estimated),
    ]

    result = {r.order_id: r for r in orders(frame(spark, columns, rows)).collect()}

    assert result[h(1)].anomalies == []
    assert result[h(2)].anomalies == ["remise au transporteur avant l'achat", "livrée sans date de livraison"]
    assert result[h(3)].anomalies == ["livrée avant la remise au transporteur", "annulée avec une date de livraison"]
    assert result[h(4)].anomalies == ["statut inconnu"]
    assert all(result[h(n)].errors == [] for n in range(1, 5))
    assert result["ABC"].errors == ["customer_id absent", "order_purchase_timestamp absent", "order_id mal formé"]


def test_amounts_become_integer_centavos(spark):
    columns = ["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"]
    limit = "2017-09-19 09:45:35"
    rows = [
        (h(1), "1", h(5), h(6), limit, "0.29", "13.29"),
        (h(2), "1", h(5), h(6), limit, "58.90", "0.00"),
        (h(3), "1", h(5), h(6), limit, "1", "0"),
        (h(4), "1", h(5), h(6), limit, "12.345", "1.00"),
        (h(5), "0", h(5), h(6), limit, "0.00", "-1.00"),
    ]

    result = {r.order_id: r for r in order_items(frame(spark, columns, rows)).collect()}

    assert (result[h(1)].price_cents, result[h(1)].freight_cents) == (29, 1329)
    assert (result[h(2)].price_cents, result[h(2)].freight_cents) == (5890, 0)
    assert (result[h(3)].price_cents, result[h(3)].currency) == (100, "BRL")
    assert result[h(4)].errors == ["price illisible"]
    assert result[h(5)].errors == ["order_item_id doit commencer à 1", "price doit être positif", "freight_value négatif"]


def test_payment_anomalies_keep_the_row(spark):
    columns = ["order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value"]
    rows = [
        (h(1), "1", "credit_card", "8", "99.33"),
        (h(2), "1", "not_defined", "1", "0.00"),
        (h(3), "2", "credit_card", "0", "58.69"),
        (h(4), "1", "pix", "1", "10.00"),
        (h(5), "1", "boleto", "1", "-3.00"),
    ]

    result = {r.order_id: r for r in payments(frame(spark, columns, rows)).collect()}

    assert (result[h(1)].payment_cents, result[h(1)].anomalies) == (9933, [])
    assert result[h(2)].anomalies == ["type de paiement non défini", "paiement à zéro"]
    assert result[h(3)].anomalies == ["zéro mensualité"]
    assert result[h(4)].anomalies == ["type de paiement inconnu"]
    assert [result[h(n)].errors for n in range(1, 5)] == [[], [], [], []]
    assert result[h(5)].errors == ["payment_value négatif"]


def test_review_score_outside_range_is_rejected(spark):
    columns = ["review_id", "order_id", "review_score", "review_comment_title", "review_comment_message",
               "review_creation_date", "review_answer_timestamp"]
    rows = [
        (h(1), h(7), "5", None, "Recebi bem antes do prazo", "2018-01-18 00:00:00", "2018-01-18 21:46:59"),
        (h(2), h(7), "6", None, None, "2018-01-18 00:00:00", "2018-01-18 21:46:59"),
        (h(3), h(7), "cinq", None, None, "2018-01-18 00:00:00", None),
    ]

    result = {r.review_id: r for r in reviews(frame(spark, columns, rows)).collect()}

    assert result[h(1)].errors == []
    assert result[h(1)].review_creation_date == date(2018, 1, 18)
    assert result[h(1)].review_answer_ts == datetime(2018, 1, 18, 23, 46, 59)
    assert result[h(2)].errors == ["review_score hors de 1 à 5"]
    assert result[h(3)].errors == ["review_score illisible"]


def test_geolocation_outside_brazil_is_rejected(spark):
    columns = ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng", "geolocation_city", "geolocation_state"]
    rows = [
        ("01037", "-23.54562128115268", "-46.63929204800168", "sao paulo", "SP"),
        ("53990", "-3.8396", "-32.4114", "fernando de noronha", "PE"),
        ("28155", "38.7223", "-9.1393", "lisboa", "RJ"),
        ("1037", "-23.5", "nord", "campinas", "SP"),
    ]

    result = {r.geolocation_city: r for r in geolocation(frame(spark, columns, rows)).collect()}

    assert result["sao paulo"].errors == []
    assert result["campinas"].errors == ["geolocation_zip_code_prefix mal formé", "geolocation_lng illisible"]
    assert result["fernando de noronha"].errors == []
    assert result["lisboa"].errors == ["point hors du Brésil"]


def test_stage_table_splits_staging_and_quarantine(spark, tmp_path):
    header = ["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"]
    limit = "2017-09-19 09:45:35"
    path = write_csv(
        tmp_path,
        "items.csv",
        header,
        [
            (h(1), "1", h(5), h(6), limit, "58.90", "13.29"),
            (h(1), "1", h(5), h(6), limit, "58.90", "13.29"),
            (h(1), "2", h(5), h(6), limit, "10.00", "1.00"),
            (h(1), "2", h(5), h(6), limit, "12.00", "1.00"),
            (h(2), "1", h(5), h(6), limit, "20.00", "1.00"),
            (h(1), "3", h(5), h(6), limit, "-5.00", "1.00"),
        ],
    )
    parents = {"orders": ids(spark, "order_id", [h(1)]), "products": ids(spark, "product_id", [h(5)]),
               "sellers": ids(spark, "seller_id", [h(6)])}
    root = str(tmp_path / "staging")

    report, bad = stage_table(spark, spec("order_items"), (path, INGESTED, 6), root, parents, SECRET)

    assert {k: report[k] for k in ("lus", "copies", "chargees", "quarantaine")} == {
        "lus": 6, "copies": 1, "chargees": 1, "quarantaine": 4}
    assert report["rejets"] == {
        "clé en double avec un contenu différent": 2,
        "order_id inconnu dans orders": 1,
        "price doit être positif": 1,
    }
    staged = spark.read.format("delta").load(f"{root}/order_items").collect()
    assert [(r.order_id, r.order_item_id, r.price_cents, r.currency) for r in staged] == [(h(1), 1, 5890, "BRL")]
    assert (staged[0].ingestion_ts, staged[0].source_file) == (INGESTED, path)
    orphan = next(r for r in bad.collect() if r.errors == ["order_id inconnu dans orders"])
    assert json.loads(orphan.record)["order_id"] == h(2)
    assert orphan.table == "order_items"


def test_rerun_replaces_the_staging_table(spark, tmp_path):
    header = ["product_category_name", "product_category_name_english"]
    path = write_csv(tmp_path, "categories.csv", header, [("beleza_saude", "health_beauty")])
    root = str(tmp_path / "staging")

    for _ in range(2):
        stage_table(spark, spec("categories"), (path, INGESTED, 1), root, {}, SECRET)

    assert spark.read.format("delta").load(f"{root}/categories").count() == 1
    assert DeltaTable.forPath(spark, f"{root}/categories").history().count() == 2


def test_customer_identity_is_pseudonymised_in_staging_and_quarantine(spark, tmp_path):
    header = ["customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"]
    clear = "861eff4711a542e4b93843c6dd7febb0"
    path = write_csv(
        tmp_path,
        "customers.csv",
        header,
        [(h(1), clear, "14409", "franca", "SP"), (h(2), clear, "144", "franca", "SP")],
    )
    root = str(tmp_path / "staging")

    report, bad = stage_table(spark, spec("customers"), (path, INGESTED, 2), root, {}, SECRET)

    staged = spark.read.format("delta").load(f"{root}/customers").collect()
    assert [r.customer_key for r in staged] == [pseudonym(clear, SECRET)]
    assert "customer_unique_id" not in staged[0].asDict()
    record = bad.collect()[0].record
    assert clear not in record
    assert json.loads(record)["customer_unique_id"] == pseudonym(clear, SECRET)
    assert report["rejets"] == {"customer_zip_code_prefix mal formé": 1}


def test_unknown_category_is_flagged_not_rejected(spark, tmp_path):
    header = ["product_id", "product_category_name", "product_name_lenght", "product_description_lenght",
              "product_photos_qty", "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"]
    path = write_csv(
        tmp_path,
        "products.csv",
        header,
        [
            (h(1), "perfumaria", "40", "287", "1", "225", "16", "10", "14"),
            (h(2), "pc_gamer", "40", "287", "1", "0", "16", "10", "14"),
            (h(3), "", "", "", "", "", "", "", ""),
        ],
    )
    parents = {"categories": ids(spark, "product_category_name", ["perfumaria"])}
    root = str(tmp_path / "staging")

    report, _ = stage_table(spark, spec("products"), (path, INGESTED, 3), root, parents, SECRET)

    staged = {r.product_id: r for r in spark.read.format("delta").load(f"{root}/products").collect()}
    assert staged[h(1)].anomalies == [] and staged[h(1)].product_name_length == 40
    assert staged[h(2)].anomalies == ["poids nul", "product_category_name inconnu dans categories"]
    assert staged[h(3)].anomalies == ["catégorie absente", "poids ou dimensions absents"]
    assert (report["chargees"], report["signalees"], report["quarantaine"]) == (3, 2, 0)


def test_record_count_must_match_the_manifest(spark, tmp_path):
    header = ["product_category_name", "product_category_name_english"]
    path = write_csv(tmp_path, "categories.csv", header, [("beleza_saude", "health_beauty")])

    with pytest.raises(RuntimeError, match="1 enregistrements lus, 2 attendus"):
        stage_table(spark, spec("categories"), (path, INGESTED, 2), str(tmp_path / "staging"), {}, SECRET)
