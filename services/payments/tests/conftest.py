"""Disposable PostgreSQL only. No project .env, database or volume is used."""
from pathlib import Path
import os
import secrets
import subprocess
import time

import psycopg
from psycopg import sql
import pytest
from fastapi.testclient import TestClient

from payments.config import Settings
from payments.main import create_app

ROOT = Path(__file__).resolve().parents[3]


def script(name):
    return "\n".join(line for line in (ROOT / "database/postgres" / name).read_text(encoding="utf-8").splitlines()
                     if not line.startswith("\\"))


@pytest.fixture(scope="session")
def postgres():
    name = "aquasave-payments-test-" + secrets.token_hex(6)
    password = secrets.token_urlsafe(24)
    service_password = secrets.token_urlsafe(24)
    env = os.environ.copy()
    env["POSTGRES_PASSWORD"] = password

    def docker(*args):
        return subprocess.run(["docker", *args], env=env, text=True, capture_output=True, timeout=60, check=True).stdout.strip()

    try:
        docker("run", "-d", "--pull=never", "--name", name,
               "--label", "purpose=aquasave-payments-test",
               "--mount", "type=tmpfs,destination=/var/lib/postgresql/data,tmpfs-size=536870912",
               "-p", "127.0.0.1::5432", "-e", "POSTGRES_USER=aquasave", "-e", "POSTGRES_DB=aquasave",
               "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256", "postgres:16")
        port = int(docker("port", name, "5432/tcp").rsplit(":", 1)[1])

        def connect(database="aquasave"):
            return psycopg.connect(host="127.0.0.1", port=port, dbname=database, user="aquasave",
                                   password=password, connect_timeout=2, autocommit=True)

        for _ in range(40):
            try:
                with connect():
                    break
            except psycopg.OperationalError:
                time.sleep(0.5)
        else:
            pytest.fail("Disposable PostgreSQL did not become ready")
        with connect() as connection:
            for name_sql in ("00_schema_snapshot.sql", "03_create_roles.sql", "05_partitioning.sql", "06_payments_currency.sql", "09_payments_outbox.sql"):
                connection.execute(script(name_sql))
            connection.execute(sql.SQL("ALTER ROLE payments_service PASSWORD {}").format(sql.Literal(service_password)))
        yield {"connect": connect, "settings": Settings(password=service_password, port=port)}
    finally:
        # Also clean up if docker run timed out after actually creating the container.
        cleanup = subprocess.run(["docker", "rm", "-f", name], capture_output=True, text=True, timeout=30)
        if cleanup.returncode:
            pytest.fail("Disposable Payments container cleanup failed")


@pytest.fixture(scope="session", autouse=True)
def jwt_key():
    import secrets
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("AQUASAVE_JWT_SECRET", secrets.token_urlsafe(48))
        yield


@pytest.fixture(scope="session")
def app(postgres):
    return create_app(postgres["settings"])


@pytest.fixture(scope="session")
def client(app):
    with TestClient(app, raise_server_exceptions=False) as test_client:
        from aquasave_runtime import bearer
        test_client.headers["authorization"] = bearer("tests","payment_operator")
        yield test_client


@pytest.fixture(autouse=True)
def clean_payments(postgres):
    with postgres["connect"]() as connection:
        connection.execute("TRUNCATE payments.payments RESTART IDENTITY")


@pytest.fixture
def count(postgres):
    def rows():
        with postgres["connect"]() as connection:
            return connection.execute("SELECT count(*) FROM payments.payments").fetchone()[0]
    return rows
