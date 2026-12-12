from contextlib import asynccontextmanager
import logging
import math
import os
import re
from time import monotonic

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
import httpx
from pydantic import BaseModel, Field
from opentelemetry.trace import SpanKind, Status, StatusCode

from services.security import TOKEN_SECONDS, check_credentials, graphql_policy, issue_token, require_scope
from services.telemetry import install_telemetry, propagation

from .observability import summary
from .shopping import shop

logger = logging.getLogger("uvicorn.error")

UPSTREAMS = {
    "catalog": ("CATALOG_API_URL", "http://127.0.0.1:8000"),
    "orders": ("ORDERS_API_URL", "http://127.0.0.1:8001"),
    "inventory": ("INVENTORY_API_URL", "http://127.0.0.1:8002"),
    "payments": ("PAYMENTS_API_URL", "http://127.0.0.1:8003"),
}

ROUTES = (
    (re.compile(r"/v1/orders(?:/[0-9]+)?"), "GET", "orders", "orders:read"),
    (re.compile(r"/v1/orders"), "POST", "orders", "orders:write"),
    (re.compile(r"/v1/(?:warehouses|inventory/[0-9]+)"), "GET", "inventory", "inventory:read"),
    (re.compile(r"/v1/reservations(?:/[0-9a-fA-F-]{36}/release)?"), "POST", "inventory", "inventory:write"),
    (re.compile(r"/v1/payments/[0-9a-fA-F-]{36}"), "GET", "payments", "payments:read"),
    (re.compile(r"/v1/payments"), "POST", "payments", "payments:write"),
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
            timeout=5.0, trust_env=False, follow_redirects=False, transport=transport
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
        if path in {"/auth/token", "/auth/token/"}:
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

    @app.post("/auth/token")
    def login(credentials: Login):
        principal = check_credentials(credentials.username, credentials.password)
        return JSONResponse({
            "access_token": issue_token(principal),
            "token_type": "bearer",
            "expires_in": TOKEN_SECONDS,
            "role": principal.role,
        }, headers={"Cache-Control": "no-store"})

    @app.api_route("/graphql", methods=["GET", "POST"])
    async def graphql(request: Request):
        await graphql_policy(request)
        return await forward(request, "catalog", "/graphql")

    @app.api_route("/v1/{route:path}", methods=["GET", "POST"])
    async def rest(request: Request, route: str):
        path = f"/v1/{route}"
        for pattern, method, service, scope in ROUTES:
            if method == request.method and pattern.fullmatch(path):
                require_scope(request, scope)
                return await forward(request, service, path)
        raise HTTPException(404, "Unknown API route")

    async def ready():
        return True

    app.add_api_route("/observability/summary", summary, methods=["GET"])
    app.add_api_route("/assistant/shopping", shop, methods=["POST"])
    install_telemetry(app, ready)
    return app


async def forward(request, service, path):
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
                request.method, url, params=list(request.query_params.multi_items()),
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
