"""Shared Gateway contract and bounded Prometheus labels for Orders and Payments."""
import logging
import os
import time
import jwt
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

ISSUER = "aquasave-auth"
AUDIENCE = "aquasave-api"
OFFICIAL_ROLES = frozenset({"admin", "catalog_manager", "analyst", "logistics", "service_account", "customer"})
TECHNICAL_SUBJECTS = frozenset({"orders", "dashboard"})
SCOPES = {
    "admin": {"orders:read", "orders:write", "payments:read", "payments:write"},
    "catalog_manager": set(),
    "analyst": {"orders:read"},
    "logistics": {"orders:read"},
    "customer": {"orders:read", "orders:write"},
}
TECHNICAL_SCOPES = {
    "orders": {"payments:write"},
    "dashboard": set(),
}


def signing_key():
    key = os.getenv("AQUASAVE_JWT_SECRET", "").encode()
    return key if len(key) >= 32 else None


def bearer(subject, roles, **overrides):
    if isinstance(roles, str):
        roles = [roles]
    now = int(time.time())
    claims = dict(iss=ISSUER, aud=AUDIENCE, sub=subject, roles=list(roles), iat=now, exp=now+900)
    return "Bearer " + jwt.encode({**claims, **overrides}, signing_key(), algorithm="HS256")


def subject_of(headers):
    # Sujet lu sans vérification, seulement pour le journal des refus.
    try:
        return jwt.decode(headers[0].partition(" ")[2], options={"verify_signature": False}).get("sub", "-")
    except (jwt.InvalidTokenError, IndexError, AttributeError):
        return "-"


def authorize(headers, service, method, *, identity=None, path="-"):
    status = _authorize(headers, service, method, identity)
    if status:
        logging.getLogger("aquasave.auth").warning("access_denied service=%s sub=%s method=%s path=%s status=%s",
                                                   service, subject_of(headers), method, path, status)
    return status


def _authorize(headers, service, method, identity=None):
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
                            options={"require": ["iss", "aud", "sub", "roles", "iat", "exp"]})
        raw_roles = claims["roles"]
        subject = claims["sub"]
        known = [role for role in raw_roles if isinstance(role, str) and role in OFFICIAL_ROLES] \
            if isinstance(raw_roles, list) else []
        if (not known or len(known) != len(raw_roles) or "role" in claims
                or not isinstance(subject, str) or not subject.strip()
                or type(claims["iat"]) is not int or type(claims["exp"]) is not int
                or not 0 < claims["exp"] - claims["iat"] <= 900):
            return 401
    except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
        return 401
    if "service_account" in known:
        if subject not in TECHNICAL_SUBJECTS or len(raw_roles) != 1:
            return 403
        scopes = TECHNICAL_SCOPES[subject]
    else:
        if subject in TECHNICAL_SUBJECTS:
            return 403
        if "customer" in known:
            customer_id = claims.get("customer_id")
            if known != ["customer"] or type(customer_id) is not int or not 1 <= customer_id <= 2147483647:
                return 403
            if identity is not None:
                identity["customer_id"] = customer_id
        scopes = set().union(*(SCOPES.get(role, set()) for role in known))
        if identity is not None:
            identity["roles"] = known
    permission = "read" if method in ("GET", "HEAD") else "write"
    return None if f"{service}:{permission}" in scopes else 403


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
