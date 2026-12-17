from datetime import datetime

import pytest
from delta.tables import DeltaTable

from quality_olist import cross_checks, quality_rows, render, table_checks
from spark import spark_session
from stage_olist import write_bilan

RUN = datetime(2026, 12, 1, 15, 0, 0)
INGESTED = datetime(2026, 12, 1, 13, 4, 9)
SOURCE = "s3a://raw/olist/ingestion_ts=20261201T130409Z/olist_sellers_dataset.csv"


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-quality")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def sellers(spark, rows, staged_at=RUN):
    data = [(sid, zip_, city, "SP", [], INGESTED, SOURCE, staged_at) for sid, zip_, city in rows]
    schema = ("seller_id string, seller_zip_code_prefix string, seller_city string, seller_state string, "
              "anomalies array<string>, ingestion_ts timestamp, source_file string, staged_at timestamp")
    return spark.createDataFrame(data, schema)


def bilan(lus, copies, chargees, quarantaine, signalees=0):
    return {"run_ts": RUN, "lus": lus, "copies": copies, "chargees": chargees, "quarantaine": quarantaine,
            "signalees": signalees}


def states(checks):
    return {c["controle"]: c["etat"] for c in checks}


REQUIRED = ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"]


def test_consistent_table_passes_all_checks(spark):
    staged = sellers(spark, [("s1", "13023", "campinas"), ("s2", "13023", None)])

    checks, nulls, provenance = table_checks("sellers", bilan(3, 1, 2, 0, 1), staged, 0, ["seller_id"], REQUIRED[:2])

    assert set(states(checks).values()) == {"OK", "INFO"}
    assert nulls == {"seller_city": 1}
    assert provenance == {"fichier_source": SOURCE, "ingestion": INGESTED, "staging": RUN}
    assert next(c for c in checks if c["controle"] == "taux de signalement")["valeur"] == "50.00%"


def test_wrong_bilan_duplicate_key_and_missing_value_raise_alerts(spark):
    staged = sellers(spark, [("s1", "13023", "campinas"), ("s1", None, "franca")])

    checks, _, _ = table_checks("sellers", bilan(5, 0, 3, 0), staged, 1, ["seller_id"], REQUIRED)

    assert states(checks) == {
        "bilan exact": "ALERTE",
        "chargées présentes en staging": "ALERTE",
        "rejets présents en quarantaine": "ALERTE",
        "clé unique": "ALERTE",
        "colonnes obligatoires renseignées": "ALERTE",
        "taux de quarantaine": "OK",
        "tables issues du même lancement": "OK",
        "taux de signalement": "INFO",
    }
    missing = next(c for c in checks if c["controle"] == "colonnes obligatoires renseignées")
    assert missing["valeur"] == "seller_zip_code_prefix (1)"


def test_quarantine_rate_threshold(spark):
    staged = sellers(spark, [(f"s{n}", "13023", "campinas") for n in range(98)])

    at_limit, _, _ = table_checks("sellers", bilan(101, 1, 99, 1), staged, 1, ["seller_id"], REQUIRED)
    over, _, _ = table_checks("sellers", bilan(100, 0, 98, 2), staged, 2, ["seller_id"], REQUIRED)

    assert states(at_limit)["taux de quarantaine"] == "OK"
    assert states(over)["taux de quarantaine"] == "ALERTE"


def test_table_from_another_run_raises_an_alert(spark):
    staged = sellers(spark, [("s1", "13023", "campinas")], staged_at=datetime(2026, 11, 30, 9, 0, 0))

    checks, _, _ = table_checks("sellers", bilan(1, 0, 1, 0), staged, 0, ["seller_id"], REQUIRED)

    assert states(checks)["tables issues du même lancement"] == "ALERTE"


def test_whole_row_is_the_key_when_the_table_has_none(spark):
    staged = sellers(spark, [("s1", "13023", "campinas"), ("s1", "13023", "franca")])

    checks, _, _ = table_checks("sellers", bilan(2, 0, 2, 0), staged, 0, [], REQUIRED)

    assert states(checks)["clé unique"] == "OK"


def test_cross_checks(spark):
    orders = spark.createDataFrame(
        [("o1", "c1", "delivered"), ("o2", "c1", "delivered"), ("o3", "c2", "delivered"), ("o4", "c2", "unavailable"),
         ("o5", "c9", "delivered")],
        "order_id string, customer_id string, order_status string",
    )
    items = spark.createDataFrame(
        [("o1", 1000, 200), ("o2", 1000, 200), ("o3", 1000, 200), ("o5", 500, 0)],
        "order_id string, price_cents long, freight_cents long",
    )
    payments = spark.createDataFrame(
        [("o1", 600), ("o1", 601), ("o2", 1350), ("o3", 1100), ("o4", 0)], "order_id string, payment_cents long"
    )
    customers = spark.createDataFrame(
        [("c1", "k1", "14409", "franca", "SP"), ("c2", "k2", "14409", None, "SP")],
        "customer_id string, customer_key string, customer_zip_code_prefix string, customer_city string, customer_state string",
    )

    cross = cross_checks(orders, items, payments, customers)

    assert cross["montants"] == {
        "montants égaux": 1,
        "paiement inférieur aux articles": 1,
        "paiement supérieur aux articles": 1,
        "sans articles": 1,
        "sans paiement": 1,
    }
    assert cross["ecart_median_centavos"] in (100, 150)
    assert cross["statuts"] == {"delivered": 4, "unavailable": 1}
    assert cross["statuts_sans_articles"] == {"unavailable": 1}
    assert (cross["clients_avec_champ_absent"], cross["commandes_client_inconnu"]) == (1, 1)


def test_bilan_gets_one_row_per_table_and_run(spark, tmp_path):
    root = str(tmp_path)
    sources = {"sellers": (SOURCE, INGESTED, 3)}
    report = {"lus": 3, "copies": 1, "chargees": 1, "quarantaine": 1, "signalees": 0,
              "rejets": {"seller_zip_code_prefix mal formé": 1}, "anomalies": {}}

    sources["customers"] = (SOURCE, INGESTED, 3)
    write_bilan(spark, root, RUN, sources, {"sellers": report, "customers": report})
    write_bilan(spark, root, datetime(2026, 12, 2), sources, {"sellers": report, "customers": report})

    rows = spark.read.format("delta").load(f"{root}/_bilan").where("table = 'sellers'").orderBy("run_ts").collect()
    assert [r.run_ts for r in rows] == [RUN, datetime(2026, 12, 2)]
    assert DeltaTable.forPath(spark, f"{root}/_bilan").detail().first().numFiles == 2
    assert (rows[0].table, rows[0].source_file, rows[0].lus, rows[0].rejets) == (
        "sellers", SOURCE, 3, {"seller_zip_code_prefix mal formé": 1})


def test_report_and_quality_rows(spark):
    staged = sellers(spark, [("s1", "13023", "campinas")])
    checks, nulls, provenance = table_checks("sellers", bilan(2, 0, 1, 1), staged, 1, ["seller_id"], REQUIRED)
    results = {
        "genere_le": datetime(2026, 12, 1, 16, 0, 0),
        "lancement_staging": RUN,
        "etat": "ALERTE",
        "tables": {"sellers": {
            "bilan": {**bilan(2, 0, 1, 1), "rejets": {"seller_zip_code_prefix mal formé": 1}, "anomalies": {}},
            "controles": checks, "valeurs_absentes": nulls, "provenance": provenance}},
        "croisements": {"montants": {"montants égaux": 1}, "ecart_median_centavos": None, "statuts": {"delivered": 1},
                        "statuts_sans_articles": {}, "clients_avec_champ_absent": 0, "commandes_client_inconnu": 0},
    }

    text = render(results)
    rows = quality_rows(results)

    assert "État global : **ALERTE** (6 contrôles OK, 1 en alerte)." in text
    assert "| sellers | 2 | 0 | 1 | 1 | 0 |" in text
    assert "| sellers | rejets | seller_zip_code_prefix mal formé | 1 |" in text
    assert ("taux de quarantaine", "50.0000%", "≤ 1%", "ALERTE") in [(r[3], r[4], r[5], r[6]) for r in rows]
    assert len(rows) == len(checks) + 5
