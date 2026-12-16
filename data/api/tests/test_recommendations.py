from datetime import date, datetime, timezone

import pyarrow as pa
import pytest
from deltalake import write_deltalake

from app.core import config
from app.services import recommendations
from tests.test_contract import CONTRACT
from tests.test_routes import client, token

TS = pa.timestamp("us", tz="UTC")
RECO = pa.schema([("as_of", pa.date32()), ("product_id", pa.int32()), ("rank", pa.int32()), ("recommended_id", pa.int32()),
                  ("reason", pa.string()), ("model", pa.string()), ("window_days", pa.int32()), ("computed_at", TS)])
# Identifiants en int64 hors de la table des listes, comme peut les écrire Spark : le filtre doit convertir.
FEATURES = pa.schema([("as_of", pa.date32()), ("product_id", pa.int64()), ("category", pa.string()),
                      ("avg_price_cents", pa.int64()), ("currency", pa.string()), ("orders_30d", pa.int64()),
                      ("orders_90d", pa.int64()), ("orders_365d", pa.int64()), ("orders_total", pa.int64())])
CATALOG = pa.schema([("product_id", pa.int64()), ("status", pa.string())])
OLD, NEW, LATER = date(2026, 11, 1), date(2026, 12, 1), date(2026, 12, 17)
COMPUTED = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc)
URL = "/v1/recommendations"
LISTS = {
    1001: [(1002, "co_achat"), (1003, "categorie"), (1004, "categorie"), (1005, "populaire"), (1006, "populaire"),
           (1007, "populaire")],
    None: [(1005, "populaire"), (1006, "populaire"), (1002, "populaire"), (1004, "populaire"), (1003, "populaire")],
}


def reco_rows(as_of, lists):
    return [{"as_of": as_of, "product_id": p, "rank": i, "recommended_id": r, "reason": reason, "model": "cascade",
             "window_days": 365, "computed_at": COMPUTED}
            for p, recs in lists.items() for i, (r, reason) in enumerate(recs, start=1)]


def feature_rows(as_of, shift):
    # Les valeurs de chaque fenêtre diffèrent, et l'ancien instantané est décalé : une mauvaise lecture se voit.
    return [{"as_of": as_of, "product_id": p, "category": "robinetterie" if p < 1004 else "douche",
             "avg_price_cents": p - 1000 + shift, "currency": "EUR", "orders_30d": 1 + shift, "orders_90d": 2 + shift,
             "orders_365d": p - 1000 + 10 + shift, "orders_total": 100 + shift} for p in range(1001, 1008)]


@pytest.fixture
def tables(tmp_path, monkeypatch):
    paths = {name: str(tmp_path / name) for name in ("reco", "features", "catalog")}
    monkeypatch.setattr(config, "RECO_TABLE", paths["reco"])
    monkeypatch.setattr(config, "FEATURES_TABLE", paths["features"])
    monkeypatch.setattr(config, "CATALOG_TABLE", paths["catalog"])
    old = reco_rows(OLD, {1001: [(1007, "co_achat")], None: [(1007, "populaire")]})
    write_deltalake(paths["reco"], pa.Table.from_pylist(old + reco_rows(NEW, LISTS), schema=RECO))
    # L'ancien instantané est écrit après le nouveau : s'il était lu, ses valeurs l'emporteraient.
    write_deltalake(paths["features"], pa.Table.from_pylist(feature_rows(NEW, 0) + feature_rows(OLD, 50), schema=FEATURES))
    statuses = [{"product_id": p, "status": "inactive" if p == 1004 else "active"} for p in range(1001, 1008)]
    write_deltalake(paths["catalog"], pa.Table.from_pylist(statuses, schema=CATALOG))
    return paths


def test_known_product_gets_its_list_without_inactive_products(tables):
    result = recommendations.build(1001, limit=4, now=NOW)

    assert [(r["rank"], r["product_id"], r["reason"]) for r in result["recommendations"]] == [
        (1, 1002, "co_achat"), (2, 1003, "categorie"), (3, 1005, "populaire"), (4, 1006, "populaire")]
    assert (result["fallback"], result["model"], result["window_days"], result["as_of"]) == (False, "cascade", 365, NEW)


def test_variables_come_from_the_feature_store_at_the_same_snapshot(tables):
    first = recommendations.build(1001, limit=1, now=NOW)["recommendations"][0]

    assert first == {"rank": 1, "product_id": 1002, "reason": "co_achat", "category": "robinetterie",
                     "avg_price_cents": 2, "currency": "EUR", "orders_in_window": 12}


@pytest.mark.parametrize("product_id", [None, 9999])
def test_unknown_or_missing_product_gets_popular_products(tables, product_id):
    result = recommendations.build(product_id, limit=10, now=NOW)

    assert [r["product_id"] for r in result["recommendations"]] == [1005, 1006, 1002, 1003]
    assert (result["fallback"], result["product_id"]) == (True, product_id)


def test_limit_keeps_the_first_active_products(tables):
    assert len(recommendations.build(1001, limit=10, now=NOW)["recommendations"]) == 5
    assert [r["product_id"] for r in recommendations.build(1001, limit=2, now=NOW)["recommendations"]] == [1002, 1003]


def test_source_gives_the_table_its_version_and_age(tables):
    source = recommendations.build(1001, now=NOW)["source"]

    assert source == {"table": tables["reco"], "version": 0, "last_update": COMPUTED,
                      "age_seconds": 7 * 24 * 3600, "status": "ok"}


def test_route_serves_four_products_by_default(tables):
    response = client.get(URL, headers={"Authorization": f"Bearer {token(['catalog_manager'])}"},
                          params={"product_id": 1001})

    assert response.status_code == 200
    body = response.json()
    assert [r["product_id"] for r in body["recommendations"]] == [1002, 1003, 1005, 1006]
    assert (body["as_of"], body["recommendations"][0]["orders_in_window"]) == ("2026-12-01", 12)


@pytest.mark.parametrize("roles", [None, ["customer"], ["service_account"], ["logistics"]])
def test_route_is_open_to_visitors_and_to_any_valid_token(tables, roles):
    headers = {"Authorization": f"Bearer {token(roles)}"} if roles else {}

    assert client.get(URL, headers=headers).status_code == 200


@pytest.mark.parametrize("tok", ["pas-un-jwt", token(["analyst"], minutes=-1), token(["analyst"], secret="x" * 32),
                                 token(["analyst"], aud="autre-api"), token("analyst")])
def test_invalid_token_gives_401_even_on_the_open_route(tables, tok):
    response = client.get(URL, headers={"Authorization": f"Bearer {tok}"})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 11}, {"product_id": 0}, {"product_id": "abc"},
                                    {"product_id": 2_147_483_648}])
def test_bad_parameters_give_422(tables, params):
    assert client.get(URL, headers={"Authorization": f"Bearer {token(['analyst'])}"}, params=params).status_code == 422


def test_similar_products_are_served_before_any_sale(tables):
    similar = reco_rows(LATER, {1001: [(1002, "similaire"), (1003, "similaire")]})
    write_deltalake(tables["reco"], pa.Table.from_pylist([{**r, "model": "similarite"} for r in similar], schema=RECO),
                    mode="append")
    unsold = [{**f, "orders_30d": 0, "orders_90d": 0, "orders_365d": 0, "orders_total": 0} for f in feature_rows(LATER, 0)]
    write_deltalake(tables["features"], pa.Table.from_pylist(unsold, schema=FEATURES), mode="append")

    body = client.get(URL, params={"product_id": 1001}).json()

    assert [(r["product_id"], r["reason"], r["orders_in_window"]) for r in body["recommendations"]] == [
        (1002, "similaire", 0), (1003, "similaire", 0)]
    assert (body["model"], body["as_of"], body["fallback"]) == ("similarite", "2026-12-17", False)
    schemas = CONTRACT["components"]["schemas"]
    assert "similaire" in schemas["Recommendation"]["properties"]["reason"]["enum"]
    assert "similarite" in schemas["RecommendationList"]["properties"]["model"]["enum"]


def test_a_list_without_its_variables_gives_503(tables):
    # Liste d'un instantané que le feature store n'a pas encore : le job écrit ses tables l'une après l'autre.
    write_deltalake(tables["reco"], pa.Table.from_pylist(reco_rows(LATER, LISTS), schema=RECO), mode="append")

    assert client.get(URL, params={"product_id": 1001}).status_code == 503


@pytest.mark.parametrize("missing", ["reco", "features", "catalog"])
def test_missing_table_gives_503(tables, tmp_path, monkeypatch, missing):
    names = {"reco": "RECO_TABLE", "features": "FEATURES_TABLE", "catalog": "CATALOG_TABLE"}
    monkeypatch.setattr(config, names[missing], str(tmp_path / "absente"))

    assert client.get(URL, headers={"Authorization": f"Bearer {token(['analyst'])}"}).status_code == 503


def test_empty_table_gives_503(tmp_path, monkeypatch, tables):
    path = str(tmp_path / "vide")
    write_deltalake(path, pa.Table.from_pylist([], schema=RECO))
    monkeypatch.setattr(config, "RECO_TABLE", path)

    assert client.get(URL, headers={"Authorization": f"Bearer {token(['analyst'])}"}).status_code == 503
