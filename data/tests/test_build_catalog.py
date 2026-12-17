from datetime import datetime

import pytest

import build_catalog
from build_catalog import (
    FIELDS,
    checks,
    coverage,
    csv_metadata,
    delta_metadata,
    incomplete,
    load_entries,
    render,
    summarize,
)
from spark import spark_session

NOW = datetime(2026, 12, 2, 9, 0, 0)


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-catalog")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def entry(chemin, fmt="delta", **fields):
    base = {f: f"{f} de {chemin}" for f in FIELDS}
    base.update(chemin=chemin, zone=chemin.split("/")[0], format=fmt, cle=["id"])
    base.update(fields)
    return base


def test_catalog_file_describes_every_dataset_once():
    entries = load_entries()
    paths = [e["chemin"] for e in entries]

    assert len(paths) == len(set(paths))
    for e in entries:
        assert set(FIELDS) <= set(e), e["chemin"]
        assert e["zone"] == e["chemin"].split("/")[0]
        assert e["zone"] in ("raw", "staging", "curated", "consumption")
        assert e["format"] in ("delta", "csv", "json")
    assert incomplete(entries) == []


def test_coverage_finds_undescribed_tables_and_missing_entries():
    entries = [entry("staging/events"), entry("curated/olist/sales"), entry("raw/olist", "csv"),
               entry("raw/catalog", "json")]
    found = {"staging/events", "consumption/new_kpi"}

    undescribed, missing = coverage(entries, found, csv_present=set())

    assert undescribed == ["consumption/new_kpi"]
    assert missing == ["curated/olist/sales", "raw/olist", "raw/catalog"]
    assert coverage(entries, found, csv_present={"raw/olist", "raw/catalog"})[1] == ["curated/olist/sales"]


def test_pattern_entry_covers_every_run():
    entries = [entry("consumption/t09/*/orders_per_minute")]
    found = {"consumption/t09/20261130T151743Z/orders_per_minute", "consumption/t09/20261130T155635Z/orders_per_minute"}

    assert coverage(entries, found, set()) == ([], [])
    assert coverage(entries, set(), set()) == ([], ["consumption/t09/*/orders_per_minute"])


def test_empty_required_fields_raise_an_alert():
    entries = [entry("staging/events", responsable=" "), entry("curated/olist/sales", frequence=None)]

    assert incomplete(entries) == ["staging/events : responsable", "curated/olist/sales : frequence"]
    states = {c["controle"]: c["etat"] for c in checks(entries, {"staging/events", "curated/olist/sales"}, set())}
    assert states == {
        "toute table Delta du lake est décrite": "OK",
        "toute entrée attendue au démarrage existe dans le lake": "OK",
        "entrées produites à la demande (profil olist, scripts de preuve)": "INFO",
        "origine, responsable, fréquence, exposition et conservation renseignés": "ALERTE",
    }


def test_fresh_lake_only_alerts_on_tables_expected_at_startup():
    entries = [entry("staging/events"), entry("curated/olist/sales", a_la_demande=True),
               entry("consumption/preuve-paniers/*/alerts", a_la_demande=True)]

    fresh = {c["controle"]: c for c in checks(entries, {"staging/events"}, set())}
    assert fresh["toute entrée attendue au démarrage existe dans le lake"]["etat"] == "OK"
    pending = fresh["entrées produites à la demande (profil olist, scripts de preuve)"]
    assert pending["etat"] == "INFO"
    assert pending["valeur"] == ("0 présentes sur 2, pas encore produites : "
                                 "curated/olist/sales, consumption/preuve-paniers/*/alerts")

    empty = {c["controle"]: c["etat"] for c in checks(entries, set(), set())}
    assert empty["toute entrée attendue au démarrage existe dans le lake"] == "ALERTE"


def test_catalog_marks_olist_and_proof_tables_as_on_demand():
    on_demand = {e["chemin"] for e in load_entries() if e.get("a_la_demande")}

    assert "curated/olist/sales" in on_demand
    assert "consumption/preuve-paniers/*/alerts" in on_demand
    assert not on_demand & {"raw/kafka_events", "curated/events/orders", "consumption/reco/aquasave_recommendations",
                            "consumption/data_catalog"}


def test_delta_metadata_reads_the_real_table(spark, tmp_path):
    uri = str(tmp_path / "sales")
    df = spark.createDataFrame([("o1", 1, "2017-10-02"), ("o2", 1, "2017-10-03")], "order_id string, item int, day string")
    df.write.format("delta").partitionBy("day").save(uri)
    df.limit(1).write.format("delta").mode("append").save(uri)

    meta = delta_metadata(spark, uri)

    assert (meta["lignes"], meta["version"], meta["operation"]) == (3, 1, "WRITE")
    assert meta["partitions"] == ["day"]
    assert meta["fichiers"] >= 2 and meta["octets"] > 0
    assert meta["schema"] == ["order_id string", "item int", "day string"]


def test_delta_metadata_sees_a_write_made_since_the_last_read(spark, tmp_path):
    uri = str(tmp_path / "orders")
    df = spark.createDataFrame([("o1", 1)], "order_id string, item int")
    df.write.format("delta").save(uri)
    assert delta_metadata(spark, uri)["lignes"] == 1

    df.write.format("delta").mode("append").save(uri)

    meta = delta_metadata(spark, uri)
    assert (meta["lignes"], meta["version"]) == (2, 1)


def test_delta_metadata_frees_the_table_state_each_time(spark, tmp_path, monkeypatch):
    uri = str(tmp_path / "orders")
    spark.createDataFrame([("o1", 1)], "order_id string, item int").write.format("delta").save(uri)
    freed = []
    monkeypatch.setattr(build_catalog, "clear_delta_cache", freed.append)

    delta_metadata(spark, uri)
    delta_metadata(spark, uri)

    assert freed == [spark, spark]


def test_csv_metadata_uses_the_latest_deposit_of_each_file():
    first = {"ingere_le": "2026-12-01T13:04:09+00:00", "fichiers": [
        {"fichier": "a.csv", "enregistrements": 10, "taille_octets": 100},
        {"fichier": "b.csv", "enregistrements": 5, "taille_octets": 50},
    ]}
    second = {"ingere_le": "2026-12-02T08:00:00+00:00", "fichiers": [
        {"fichier": "a.csv", "enregistrements": 12, "taille_octets": 120},
    ]}

    meta = csv_metadata([("olist/ingestion_ts=20261202T080000Z", second), ("olist/ingestion_ts=20261201T130409Z", first)])

    assert (meta["lignes"], meta["fichiers"], meta["octets"], meta["version"]) == (17, 2, 170, 2)
    assert meta["derniere_ecriture"] == datetime(2026, 12, 2, 8, 0, 0)
    assert meta["schema"] == ["a.csv (12 enregistrements)", "b.csv (5 enregistrements)"]


def test_summary_adds_up_pattern_tables_and_renders():
    metas = [
        {"lignes": 3, "version": 4, "derniere_ecriture": datetime(2026, 11, 30, 15), "fichiers": 2, "octets": 2000,
         "partitions": [], "schema": ["window_start timestamp"]},
        {"lignes": 5, "version": 7, "derniere_ecriture": datetime(2026, 11, 30, 16), "fichiers": 3, "octets": 3000,
         "partitions": [], "schema": ["window_start timestamp"]},
    ]
    row = summarize(entry("consumption/t09/*/orders_per_minute", cle=["window_start"]), metas, NOW)
    empty = summarize(entry("curated/olist/sales"), [], NOW)

    assert (row["tables"], row["lignes"], row["version"], row["fichiers"], row["octets"]) == (2, 8, 7, 5, 5000)
    assert (row["derniere_ecriture"], row["cle"]) == (datetime(2026, 11, 30, 16), "window_start")
    assert (empty["tables"], empty["lignes"], empty["derniere_ecriture"]) == (0, None, None)

    text = render([row, empty], checks([entry("curated/olist/sales")], set(), set()), NOW)
    assert "État des contrôles : **ALERTE**" in text
    assert "| consumption | `consumption/t09/*/orders_per_minute` |" in text
    assert "| 8 | 2026-11-30 16:00:00 |" in text
