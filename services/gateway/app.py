from contextlib import asynccontextmanager
import json
import logging
import math
import os
import re
from time import monotonic

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
import httpx
import jwt
import time
from pydantic import BaseModel, ConfigDict, Field
from opentelemetry.trace import SpanKind, Status, StatusCode

from services.security import AUDIENCE, ISSUER, Principal, TOKEN_SECONDS, signing_key, authenticate, check_credentials, graphql_policy, issue_token, require_scope
from services.telemetry import install_telemetry, propagation

from .observability import summary
from .shopping import shop

logger = logging.getLogger("uvicorn.error")

UPSTREAMS = {
    "catalog": ("CATALOG_API_URL", "http://127.0.0.1:8000"),
    "orders": ("ORDERS_API_URL", "http://127.0.0.1:8083"),
    "inventory": ("INVENTORY_API_URL", "http://127.0.0.1:8081"),
    "payments": ("PAYMENTS_API_URL", "http://127.0.0.1:8082"),
    "dashboard": ("DASHBOARD_API_URL", "http://127.0.0.1:8010"),
}

ROUTES = (
    (re.compile(r"/v1/orders(?:/[0-9]+)?"), "GET", "orders", "orders:read"),
    (re.compile(r"/v1/orders"), "POST", "orders", "orders:write"),
    (re.compile(r"/v1/warehouses"), "GET", "inventory", "inventory:warehouses"),
    (re.compile(r"/v1/inventory(?:/[0-9]+)?"), "GET", "inventory", "inventory:read"),
    (re.compile(r"/v1/(?:warehouses|inventory)"), "POST", "inventory", "inventory:manage"),
    (re.compile(r"/v1/inventory/[0-9]+"), "PUT", "inventory", "inventory:manage"),
    (re.compile(r"/v1/reservations"), "POST", "inventory", "inventory:reserve"),
    (re.compile(r"/v1/reservations/[0-9a-fA-F-]{36}/confirm"), "POST", "inventory", "inventory:confirm"),
    (re.compile(r"/v1/reservations/[0-9a-fA-F-]{36}/release"), "POST", "inventory", "inventory:release"),
    (re.compile(r"/v1/payments/[0-9]+"), "GET", "payments", "payments:read"),
    (re.compile(r"/v1/payments"), "POST", "payments", "payments:write"),
    (re.compile(r"/v1/dashboard/(?:summary|alerts)"), "GET", "dashboard", "dashboard:read"),
    (re.compile(r"/v1/dashboard/warehouses"), "GET", "dashboard", "dashboard:warehouses"),
)

REQUEST_HEADERS = {"accept", "authorization", "content-type", "idempotency-key"}
RESPONSE_HEADERS = {"content-type", "www-authenticate", "retry-after"}


class FixedWindow:
    def __init__(self, limit, seconds):
        self.limit = limit
        self.seconds = seconds
        self.ends = monotonic() + seconds
        self.counts = {}

    def check(self, key):
        now = monotonic()
        if now >= self.ends:
            self.ends = now + self.seconds
            self.counts.clear()
        count = self.counts.get(key, 0)
        if count >= self.limit:
            return max(1, math.ceil(self.ends - now))
        self.counts[key] = count + 1
        return None


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{2,63}$")
    email: str = Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=12, max_length=256, repr=False)


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256, repr=False)


def positive_integer(name, default):
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(f"{name} must be positive")
    return value


def create_app(transport=None):
    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(positive_integer("GATEWAY_UPSTREAM_TIMEOUT_SECONDS", 5), connect=5.0),
            trust_env=False, follow_redirects=False, transport=transport
        ) as client:
            app.state.client = client
            app.state.upstreams = {name: os.getenv(key, default) for name, (key, default) in UPSTREAMS.items()}
            window = positive_integer("GATEWAY_WINDOW_SECONDS", 60)
            app.state.api_limit = FixedWindow(positive_integer("GATEWAY_API_LIMIT", 120), window)
            app.state.assistant_limit = FixedWindow(positive_integer("GATEWAY_ASSISTANT_LIMIT", 12), window)
            app.state.login_limit = FixedWindow(positive_integer("GATEWAY_LOGIN_LIMIT", 10), window)
            telemetry = app.state.telemetry
            telemetry.start("aquasave-gateway")
            try:
                yield
            finally:
                await telemetry.close()

    app = FastAPI(title="AquaSave API Gateway", lifespan=lifespan)

    @app.middleware("http")
    async def rate_limit(request: Request, call_next):
        path = request.url.path
        window = None
        if path.rstrip("/") in {"/auth/token", "/v1/auth/login", "/auth/register"}:
            window = app.state.login_limit
        elif path in {"/assistant/shopping", "/assistant/shopping/"}:
            window = app.state.assistant_limit
        elif path in {"/graphql", "/graphql/", "/observability/summary"} or path.startswith("/v1/"):
            window = app.state.api_limit
        if window is not None:
            address = request.client.host if request.client else "unknown"
            retry = window.check(address)
            if retry is not None:
                endpoint = path.split("/", 2)[1]
                logger.warning("access_denied status=429 endpoint=%s", endpoint)
                return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429,
                                    headers={"Retry-After": str(retry)})
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, _error):
        return JSONResponse({"detail": "Invalid request"}, status_code=422,
                            headers={"Cache-Control": "no-store"})

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    def configured_accounts():
        try:
            accounts = json.loads(os.getenv("AQUASAVE_ACCOUNTS") or "{}")
            if not isinstance(accounts, dict):
                raise ValueError
            return accounts
        except ValueError:
            raise HTTPException(503, "Authentication unavailable") from None

    async def customer_identity(request, action, payload):
        now = int(time.time())
        token = jwt.encode({
            "iss": ISSUER, "aud": AUDIENCE, "sub": "gateway-customer-auth",
            "roles": ["service_account"], "iat": now, "exp": now + 30,
        }, signing_key(), algorithm="HS256")
        try:
            response = await request.app.state.client.post(
                request.app.state.upstreams["orders"].rstrip("/") + "/internal/customer/" + action,
                headers={"Authorization": "Bearer " + token}, json=payload,
            )
        except httpx.HTTPError:
            raise HTTPException(503, "Customer accounts unavailable") from None
        if response.status_code == 401 and action == "login":
            raise HTTPException(401, "Valid credentials required", headers={"WWW-Authenticate": "Bearer"})
        if response.status_code == 409 and action == "register":
            raise HTTPException(409, "Account already exists")
        if response.status_code != (201 if action == "register" else 200):
            raise HTTPException(503, "Customer accounts unavailable")
        try:
            customer_id = response.json()["customer_id"]
            if type(customer_id) is not int or not 1 <= customer_id <= 2147483647:
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise HTTPException(503, "Customer accounts unavailable") from None
        return customer_id

    @app.post("/auth/register", status_code=201)
    async def register(request: Request, credentials: Registration):
        if credentials.username in {username.lower() for username in configured_accounts()}:
            raise HTTPException(409, "Account already exists")
        payload = credentials.model_dump()
        payload["email"] = credentials.email.lower()
        await customer_identity(request, "register", payload)
        return JSONResponse({"username": credentials.username, "role": "customer"}, status_code=201,
                            headers={"Cache-Control": "no-store"})

    @app.post("/auth/token")
    @app.post("/v1/auth/login")
    async def login(request: Request, credentials: Login):
        if credentials.username in configured_accounts():
            principal = check_credentials(credentials.username, credentials.password)
        elif re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,63}", credentials.username):
            customer_id = await customer_identity(request, "login", credentials.model_dump())
            principal = Principal(credentials.username, "customer", customer_id)
        else:
            raise HTTPException(401, "Valid credentials required", headers={"WWW-Authenticate": "Bearer"})
        return JSONResponse({
            "access_token": issue_token(principal),
            "token_type": "bearer",
            "expires_in": TOKEN_SECONDS,
            "role": principal.role,
            "roles": [principal.canonical_role],
        }, headers={"Cache-Control": "no-store"})

    @app.get("/auth/me")
    def profile(request: Request):
        principal = authenticate(request)
        return JSONResponse({
            "username": principal.subject, "role": principal.canonical_role,
            "customer_id": principal.customer_id,
        }, headers={"Cache-Control": "no-store"})

    @app.api_route("/graphql", methods=["GET", "POST"])
    @app.api_route("/v1/graphql", methods=["GET", "POST"])
    async def graphql(request: Request):
        await graphql_policy(request)
        return await forward(request, "catalog", "/graphql")

    @app.get("/v1/recommendations")
    async def recommendations(request: Request):
        if "authorization" in request.headers:
            authenticate(request)
        return await forward(request, "dashboard", "/v1/recommendations")

    @app.api_route("/v1/{route:path}", methods=["GET", "POST", "PUT"])
    async def rest(request: Request, route: str):
        path = f"/v1/{route}"
        for pattern, method, service, scope in ROUTES:
            if method == request.method and pattern.fullmatch(path):
                require_scope(request, scope)
                if service == "payments" and request.method == "GET":
                    payment_id = path.rsplit("/", 1)[-1]
                    if len(payment_id) > 10 or not 1 <= int(payment_id) <= 2147483647:
                        raise HTTPException(422, "Invalid payment identifier")
                if request.method == "GET" and re.fullmatch(r"/v1/inventory/[0-9]+", path):
                    return await forward(request, service, "/v1/inventory",
                                         params={"product_id": path.rsplit("/", 1)[-1]})
                return await forward(request, service, path)
        raise HTTPException(404, "Unknown API route")

    async def ready():
        return True

    app.add_api_route("/observability/summary", summary, methods=["GET"])
    app.add_api_route("/assistant/shopping", shop, methods=["POST"])
    install_telemetry(app, ready)
    return app


async def forward(request, service, path, *, params=None):
    headers = {key: value for key, value in request.headers.items() if key in REQUEST_HEADERS}
    url = request.app.state.upstreams[service].rstrip("/") + path
    tracer = request.app.state.telemetry.tracer
    with tracer.start_as_current_span(
        f"{request.method} {service}", kind=SpanKind.CLIENT,
        record_exception=False, set_status_on_exception=False,
    ) as span:
        span.set_attribute("aquasave.upstream", service)
        span.set_attribute("http.request.method", request.method)
        propagation.inject(headers)
        try:
            upstream = await request.app.state.client.request(
                request.method, url, params=params if params is not None else list(request.query_params.multi_items()),
                headers=headers, content=await request.body(),
            )
        except httpx.TimeoutException:
            span.set_status(Status(StatusCode.ERROR))
            span.set_attribute("error.type", "timeout")
            logger.warning("upstream_error service=%s status=504", service)
            raise HTTPException(504, "Upstream timed out") from None
        except httpx.HTTPError:
            span.set_status(Status(StatusCode.ERROR))
            span.set_attribute("error.type", "connection")
            logger.warning("upstream_error service=%s status=502", service)
            raise HTTPException(502, "Upstream unavailable") from None
        span.set_attribute("http.response.status_code", upstream.status_code)
        if upstream.status_code >= 500:
            span.set_status(Status(StatusCode.ERROR))
            logger.warning("upstream_error service=%s status=%s", service, upstream.status_code)
    return Response(
        content=upstream.content, status_code=upstream.status_code,
        headers={key: value for key, value in upstream.headers.items() if key in RESPONSE_HEADERS},
    )


app = create_app()
