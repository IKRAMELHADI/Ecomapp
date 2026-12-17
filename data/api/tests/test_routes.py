import logging
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core import config
from app.main import app
from app.security.auth import service_token
from tests.test_summary import at, write

client = TestClient(app)
URL = "/v1/dashboard/summary"


def token(roles, sub="ikram", minutes=15, secret=None, **other):
    now = datetime.now(timezone.utc)
    claims = {"iss": config.JWT_ISSUER, "aud": config.JWT_AUDIENCE, "sub": sub, "roles": roles, "iat": now,
              "exp": now + timedelta(minutes=minutes), **other}
    # None retire le champ : un jeton sans émetteur, sans audience ou sans date d'émission.
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, secret or config.JWT_SECRET, algorithm="HS256")


def get(tok=None, **params):
    headers = {"Authorization": f"Bearer {tok}"} if tok else {}
    return client.get(URL, headers=headers, params=params)


@pytest.fixture
def table(tmp_path, monkeypatch):
    path = str(tmp_path / "orders_per_minute")
    monkeypatch.setattr(config, "ORDERS_TABLE", path)
    # Absente : sans cela, la configuration pointerait vers MinIO.
    monkeypatch.setattr(config, "CART_SESSIONS_TABLE", str(tmp_path / "cart_sessions"))
    write(path, [(at(8, 0), 2, 9_980, at(8, 1))])
    return path


@pytest.mark.parametrize("tok", [None, "pas-un-jwt", token(["analyst"], minutes=-1), token(["analyst"], secret="x" * 32),
                                 token("analyst"), jwt.encode({"sub": "ikram", "roles": ["analyst"]}, "s" * 32),
                                 token(["analyst"], iss="autre-emetteur"), token(["analyst"], iss=None),
                                 token(["analyst"], aud="autre-api"), token(["analyst"], aud=None),
                                 token(["analyst"], iat=None)])
def test_missing_invalid_or_expired_token_gives_401(table, tok):
    response = get(tok)

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("tok, params, status, detail", [
    (None, {}, 401, "authentification requise"),
    (token(["service_account"], sub="orders-service"), {}, 403, "rôle non autorisé"),
    (token(["analyst"]), {"date": "02/12/2026"}, 422, "paramètre mal formé ou hors bornes"),
])
def test_errors_use_the_common_problem_format(table, tok, params, status, detail):
    response = get(tok, **params)

    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json() == {"type": "about:blank", "title": "Erreur de l'API Dashboard", "status": status,
                               "detail": detail, "instance": "/v1/dashboard/summary"}


def test_service_account_gets_403_and_is_logged(table, caplog):
    with caplog.at_level(logging.WARNING, logger="dashboard.security"):
        response = get(token(["service_account"], sub="orders-service"))

    assert response.status_code == 403
    assert "refus 403 utilisateur=orders-service action=GET /v1/dashboard/summary" in caplog.text


def test_the_token_sent_to_stock_does_not_open_the_dashboard(caplog):
    with caplog.at_level(logging.WARNING, logger="dashboard.security"):
        response = get(service_token())

    assert response.status_code == 403
    assert "refus 403 utilisateur=dashboard action=GET /v1/dashboard/summary" in caplog.text


@pytest.mark.parametrize("url", [URL, "/v1/dashboard/alerts", "/v1/dashboard/warehouses"])
def test_customer_gets_403_on_the_dashboard_and_is_logged(url, caplog):
    with caplog.at_level(logging.WARNING, logger="dashboard.security"):
        response = client.get(url, headers={"Authorization": f"Bearer {token(['customer'], sub='c-01')}"})

    assert response.status_code == 403
    assert f"refus 403 utilisateur=c-01 action=GET {url}" in caplog.text


@pytest.mark.parametrize("role", ["admin", "catalog_manager", "analyst", "logistics"])
def test_readers_get_the_summary(table, role):
    response = get(token(["service_account", role]), date="2026-12-02")

    assert response.status_code == 200
    body = response.json()
    assert (body["date"], body["orders"], body["revenue_cents"], body["average_basket_cents"]) == ("2026-12-02", 2, 9_980, 4_990)
    assert body["orders_by_hour"] == [{"hour": "2026-12-02T08:00:00Z", "orders": 2, "revenue_cents": 9_980}]
    assert (body["abandoned_carts"], body["sources"]["paniers"]["status"]) == (None, "indisponible")


def test_bad_date_gives_422(table):
    assert get(token(["analyst"]), date="02/12/2026").status_code == 422


def test_missing_table_gives_503(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ORDERS_TABLE", str(tmp_path / "absente"))

    assert get(token(["analyst"])).status_code == 503
