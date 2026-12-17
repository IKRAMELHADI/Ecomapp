"""Base PostgreSQL jetable fournie par l'appelant (AUTH_TEST_DB_HOST), jamais la base du projet."""
import os
import secrets

import pytest

if not os.environ.get("AUTH_TEST_DB_HOST"):
    pytest.skip("AUTH_TEST_DB_HOST absent : lancer les tests avec une base jetable", allow_module_level=True)

os.environ.update(
    AUTH_DB_HOST=os.environ["AUTH_TEST_DB_HOST"],
    AUTH_DB_PORT=os.environ.get("AUTH_TEST_DB_PORT", "5432"),
    AUTH_DB_PASSWORD=os.environ["AUTH_TEST_DB_PASSWORD"],
    AQUASAVE_JWT_SECRET=secrets.token_urlsafe(48),
    AQUASAVE_DEMO_PASSWORD="demo-password-for-tests",
)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client
