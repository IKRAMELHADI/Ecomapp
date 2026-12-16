"""Shared Gateway contract and bounded Prometheus labels for Orders and Payments."""
import os
import time
import jwt
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

ISSUER = "aquasave-gateway"
AUDIENCE = "aquasave-api"
SCOPES = {
    "viewer": set(),
    "catalog_manager": {"catalog:write"},
    "logistics_operator": {"inventory:read", "inventory:write"},
    "payment_operator": {"payments:read", "payments:write"},
    "order_operator": {"orders:read", "orders:write"},
    "orders_service": {"inventory:read", "inventory:write", "payments:write"},
}


def signing_key():
    key = os.getenv("AQUASAVE_JWT_SECRET", "").encode()
    return key if len(key) >= 32 else None


def bearer(subject, role, **overrides):
    now = int(time.time())
    claims = dict(iss=ISSUER, aud=AUDIENCE, sub=subject, role=role, iat=now, exp=now+900)
    return "Bearer " + jwt.encode({**claims, **overrides}, signing_key(), algorithm="HS256")


def authorize(headers, service, method):
    key = signing_key()
    if not key:
        return 503
    if len(headers) != 1:
        return 401
    scheme, _, token = headers[0].partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 4096:
        return 401
    try:
        claims = jwt.decode(token, key, algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE,
                            options={"require": ["iss", "aud", "sub", "role", "iat", "exp"]})
        role = claims["role"]
        if (not isinstance(role, str) or role not in SCOPES or not claims["sub"]
                or not isinstance(claims["sub"], str)
                or type(claims["iat"]) is not int or type(claims["exp"]) is not int
                or not 0 < claims["exp"] - claims["iat"] <= 900):
            return 401
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
        return 401
    permission = "read" if method in ("GET", "HEAD") else "write"
    return None if f"{service}:{permission}" in SCOPES[role] else 403


class Telemetry:
    def __init__(self, schema):
        self.registry = CollectorRegistry()
        self.requests = Counter("aquasave_http_requests_total", "Completed requests", ["status_class"],
                                registry=self.registry)
        for group in ("1xx","2xx","3xx","4xx","5xx"):
            self.requests.labels(group)
        self.duration = Histogram("aquasave_http_request_duration_seconds", "HTTP duration",
            buckets=(.005,.01,.025,.05,.1,.25,.5,1,2.5,5,10), registry=self.registry)
        self.ready = Gauge("aquasave_service_ready", "Dependencies accessible", registry=self.registry)
        self.outbox = Gauge("aquasave_outbox_events", "Outbox snapshot", ["state"], registry=self.registry)
        if schema not in ("payments","orders"):
            raise ValueError("Invalid service")
        self.query = f"""SELECT count(*) FILTER (WHERE NOT published) AS pending,
            count(*) FILTER (WHERE published) AS published,
            count(*) FILTER (WHERE last_error IS NOT NULL AND NOT published) AS errors,
            coalesce(sum(attempts),0) AS retries FROM {schema}.outbox"""

    def observe(self, status, start):
        self.requests.labels(f"{status//100}xx").inc()
        self.duration.observe(time.perf_counter()-start)

    def probe(self, pool, metrics=False):
        try:
            with pool.connection(timeout=1) as conn:
                row = conn.execute(self.query if metrics else "SELECT 1").fetchone()
            if metrics:
                for key, value in row.items():
                    self.outbox.labels(key).set(value)
            ok = bool(signing_key())
        except Exception:
            ok = False
            if metrics:
                for key in ("pending","published","errors","retries"):
                    self.outbox.labels(key).set(float("nan"))
        self.ready.set(int(ok))
        return ok

    def render(self):
        return generate_latest(self.registry)
