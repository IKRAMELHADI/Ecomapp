"""Real Inventory + Payments + Catalog on a disposable PostgreSQL + disposable MongoDB; never the project database."""
from pathlib import Path
import os
from contextlib import contextmanager
import io
import tempfile
import zipfile
import secrets
import socket
import subprocess
import sys
import time
import urllib.request

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "orders.settings")
import django
django.setup()
from django.test import Client
import psycopg
from psycopg import sql
import pytest

from orders.clients.http import CircuitBreaker
from orders.clients.runtime import get_runtime, close_runtime

ROOT=Path(__file__).resolve().parents[3]


def script(name):
    return "\n".join(line for line in (ROOT/"database/postgres"/name).read_text(encoding="utf-8").splitlines()
                     if not line.startswith("\\"))


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def platform():
    with temporary_platform() as services:
        yield services


@contextmanager
def temporary_platform():
    name="aquasave-orders-test-"+secrets.token_hex(6)
    owner_password=secrets.token_urlsafe(24)
    credentials={role:secrets.token_urlsafe(24) for role in ("orders_service","payments_service","inventory_service")}
    processes={}
    mongo_name=name+"-mongo"
    mongo_started=False
    postgres_started=False
    env=os.environ.copy()
    env["POSTGRES_PASSWORD"]=owner_password
    patch=pytest.MonkeyPatch()
    patch.setenv("AQUASAVE_JWT_SECRET",secrets.token_urlsafe(48))

    def docker(*args):
        return subprocess.run(["docker",*args],env=env,text=True,capture_output=True,timeout=60,check=True).stdout.strip()

    def stop(service):
        process=processes.pop(service,None)
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait(timeout=5)

    archive_dir = tempfile.TemporaryDirectory(prefix="smartstock-catalog-")
    try:
        # Keep collaborators' sources out of the working directory.
        catalog_ref = os.environ.get("TEST_CATALOG_REF", "b738d33f4f7abde0ee1e2840dafe01cf46b2c016")
        snapshot = subprocess.check_output(["git","archive","--format=zip",catalog_ref,
            "services/catalog","services/security.py","services/telemetry.py"],cwd=ROOT)
        with zipfile.ZipFile(io.BytesIO(snapshot)) as archive:
            archive.extractall(archive_dir.name)
        jar=Path(os.environ.get("TEST_INVENTORY_JAR", ROOT/"services/stock-service/target/inventory-0.1.0-SNAPSHOT-app.jar"))
        assert jar.exists(),"Build the Inventory JAR before running Orders integration tests"
        sources=list((ROOT/"services/stock-service/src/main").rglob("*.java"))+list((ROOT/"services/stock-service/src/main").rglob("*.properties"))
        assert jar.stat().st_mtime>=max(p.stat().st_mtime for p in sources),"Inventory JAR is stale; rebuild it"
        docker("run","-d","--pull=never","--name",name,"--label","purpose=aquasave-orders-test",
               "--mount","type=tmpfs,destination=/var/lib/postgresql/data,tmpfs-size=536870912",
               "-p","127.0.0.1::5432","-e","POSTGRES_USER=aquasave","-e","POSTGRES_DB=aquasave",
               "-e","POSTGRES_PASSWORD","-e","POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256","postgres:16")
        postgres_started=True
        pg_port=int(docker("port",name,"5432/tcp").rsplit(":",1)[1])

        def connect():
            return psycopg.connect(host="127.0.0.1",port=pg_port,dbname="aquasave",user="aquasave",
                                   password=owner_password,connect_timeout=2,autocommit=True)

        for _ in range(40):
            try:
                with connect():
                    break
            except psycopg.OperationalError:
                time.sleep(0.5)
        else:
            pytest.fail("Disposable PostgreSQL did not become ready")
        with connect() as connection:
            for filename in ("00_schema_snapshot.sql","03_create_roles.sql","05_partitioning.sql","06_payments_currency.sql","07_orders_checkout.sql","08_orders_outbox.sql","09_payments_outbox.sql","10_inventory_outbox.sql","11_saga_correlation.sql","12_inventory_delivery.sql", "15_smartstock.sql", "16_customer_accounts.sql", "18_order_status_events.sql"):
                connection.execute(script(filename))
            for role,password in credentials.items():
                connection.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role),sql.Literal(password)))

        docker("run","-d","--pull=never","--name",mongo_name,"-p","127.0.0.1::27017","mongo:8")
        mongo_started=True
        mongo_port=int(docker("port",mongo_name,"27017/tcp").rsplit(":",1)[1])
        import pymongo
        mongo_client = pymongo.MongoClient(f"mongodb://127.0.0.1:{mongo_port}", serverSelectionTimeoutMS=5000)
        mongo_client.admin.command("ping")
        catalog_db = mongo_client["catalog"]
        products_collection = catalog_db["products"]
        products_collection.create_index("product_id", unique=True)
        products_collection.update_one(
            {"product_id": 101},
            {"$setOnInsert": {
                "product_id": 101,
                "name": "Produit Test",
                "category": "Test",
                "description": "Produit pour tests",
                "price_cents": 750,
                "active": True,
                "attributes": {"test": True}
            }},
            upsert=True
        )

        inventory_port, payments_port, catalog_port = free_port(), free_port(), free_port()
        inventory_url = f"http://127.0.0.1:{inventory_port}"
        payments_url = f"http://127.0.0.1:{payments_port}"
        catalog_url = f"http://127.0.0.1:{catalog_port}"

        def start(service):
            child_env = os.environ.copy()
            if service == "inventory":
                child_env.update(INVENTORY_DB_URL=f"jdbc:postgresql://127.0.0.1:{pg_port}/aquasave", INVENTORY_DB_USER="inventory_service",
                                 INVENTORY_DB_PASSWORD=credentials["inventory_service"], INVENTORY_HOST="127.0.0.1", OUTBOX_ENABLED="false", INVENTORY_PORT=str(inventory_port))
                java = str(Path(os.environ["JAVA_HOME"])/"bin/java.exe") if os.name=="nt" else "java"
                args = [java, "-jar", str(jar), "--debug=false", "--logging.level.root=WARN"]
                cwd = ROOT/"services/stock-service"
                probe = inventory_url + "/ready"
            elif service == "payments":
                child_env.update(PAYMENTS_DB_HOST="127.0.0.1", PAYMENTS_DB_PORT=str(pg_port), PAYMENTS_DB_NAME="aquasave",
                                 PAYMENTS_DB_USER="payments_service", PAYMENTS_DB_PASSWORD=credentials["payments_service"])
                args = [sys.executable, "-B", "-m", "uvicorn", "payments.main:create_app", "--factory", "--host", "127.0.0.1",
                      "--port", str(payments_port), "--no-access-log", "--log-level", "warning"]
                cwd = ROOT/"services/payment-service"
                probe = payments_url + "/openapi.json"
            else:  # catalog
                child_env.update(
                    CATALOG_MONGO_URI=f"mongodb://127.0.0.1:{mongo_port}",
                    CATALOG_MONGO_DB="catalog",
                    MONGO_ROOT_USER="aquasave",
                    MONGO_ROOT_PASSWORD="aquasave",
                    AQUASAVE_JWT_SECRET="test-secret-key-for-testing-purposes-only-32chars",
                    AQUASAVE_ACCOUNTS="{}",
                )
                args = [sys.executable, "-B", "-m", "uvicorn", "services.catalog.app:app", "--host", "127.0.0.1",
                      "--port", str(catalog_port), "--no-access-log", "--log-level", "warning"]
                cwd = Path(archive_dir.name)
                probe = catalog_url + "/health"
            process = subprocess.Popen(args, cwd=cwd, env=child_env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            processes[service] = process
            for _ in range(120):
                if process.poll() is not None:
                    raise RuntimeError(f"Temporary {service} process exited")
                try:
                    with urllib.request.urlopen(probe, timeout=2) as response:
                        if response.status == 200:
                            return
                except OSError:
                    time.sleep(0.25)
            raise RuntimeError(f"Temporary {service} did not become ready")

        start("inventory"); start("payments"); start("catalog")
        for key, value in {"ORDERS_DB_HOST": "127.0.0.1", "ORDERS_DB_PORT": str(pg_port), "ORDERS_DB_NAME": "aquasave",
                          "ORDERS_DB_USER": "orders_service", "ORDERS_DB_PASSWORD": credentials["orders_service"],
                          "INVENTORY_URL": inventory_url, "PAYMENTS_URL": payments_url, "CATALOG_URL": catalog_url}.items():
            patch.setenv(key, value)
        yield {"connect": connect, "start": start, "stop": stop, "products": products_collection}
    finally:
        close_runtime()
        stop("payments"); stop("inventory"); stop("catalog")
        patch.undo()
        if mongo_started:
            docker("rm","-fv",mongo_name)
        if postgres_started:
            docker("rm","-fv",name)
        # Windows can hold the working directory for a moment after process exit.
        for attempt in range(20):
            try:
                archive_dir.cleanup()
                break
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(.25)


@pytest.fixture(autouse=True)
def clean(platform):
    close_runtime()
    runtime=get_runtime()
    runtime.inventory.breaker=CircuitBreaker()
    runtime.payments.breaker=CircuitBreaker()
    with platform["connect"]() as connection:
        connection.execute("""
            TRUNCATE orders.outbox,inventory.outbox,payments.outbox,orders.checkout_requests,orders.order_items,orders.orders,orders.customers,
                     inventory.stock_reservations,inventory.stock,inventory.warehouses,payments.payments
                     RESTART IDENTITY CASCADE;
            INSERT INTO orders.customers(name,email) VALUES ('Orders test','orders-test@example.invalid');
            INSERT INTO inventory.warehouses(id,name,capacity_units) VALUES (1,'Orders test',1000);
            INSERT INTO inventory.stock(product_id,warehouse_id,quantity,reserved_quantity) VALUES (101,1,20,0);
        """)


@pytest.fixture
def client():
    from aquasave_runtime import bearer
    return Client(raise_request_exception=False, HTTP_AUTHORIZATION=bearer("tests",["admin"]))


@pytest.fixture
def inspect(platform):
    def query(statement,*parameters):
        with platform["connect"]() as connection:
            return connection.execute(statement,parameters).fetchall()
    return query
