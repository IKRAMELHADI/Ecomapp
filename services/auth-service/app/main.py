import logging
from contextlib import asynccontextmanager
from time import perf_counter

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest

from app.core import config, db
from app.routers import auth as auth_router
from app.services import auth

logger = logging.getLogger("uvicorn.error")
registry = CollectorRegistry()
# Mêmes noms de métriques que les autres services (découpage : mêmes métriques pour Prometheus).
REQUESTS = Counter("aquasave_http_requests_total", "Completed HTTP requests", ("status_class",), registry=registry)
LATENCY = Histogram("aquasave_http_request_duration_seconds", "HTTP request duration",
                    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10), registry=registry)
READY = Gauge("aquasave_service_ready", "Service can reach its required dependencies", registry=registry)


@asynccontextmanager
async def lifespan(app):
    if len(config.JWT_SECRET.encode()) < 32:
        raise RuntimeError("AQUASAVE_JWT_SECRET doit faire au moins 32 octets")
    db.open_pool()
    logger.info("comptes de démonstration créés : %s", auth.seed_demo_accounts())
    yield
    db.close_pool()


app = FastAPI(title="AquaSave Auth", version="1.0.0", lifespan=lifespan)
app.include_router(auth_router.router)


@app.middleware("http")
async def observe(request: Request, call_next):
    if request.url.path in ("/health", "/ready", "/metrics"):
        return await call_next(request)
    started = perf_counter()
    response = await call_next(request)
    REQUESTS.labels(f"{response.status_code // 100}xx").inc()
    LATENCY.observe(perf_counter() - started)
    return response


def database_ready():
    try:
        with db.connection() as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    ok = database_ready()
    return JSONResponse({"ready": ok}, status_code=200 if ok else 503)


@app.get("/metrics")
def metrics():
    READY.set(int(database_ready()))
    return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)
