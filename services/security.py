"""Shared JWT validation and permissions for AquaSave services."""

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import logging
import os
import secrets
import time

from fastapi import HTTPException, Request
from graphql import GraphQLError, OperationType, get_operation_ast, parse
import jwt

ISSUER = "aquasave-gateway"
AUDIENCE = "aquasave-api"
TOKEN_SECONDS = 900
RESERVATION_SCOPES = frozenset({"inventory:reserve", "inventory:confirm", "inventory:release"})
ROLE_SCOPES = {
    "admin": frozenset({"inventory:warehouses", "inventory:read", "inventory:manage", "catalog:write", "dashboard:read",
                        "dashboard:warehouses", "orders:read", "orders:write",
                        "payments:read", "payments:write"}) | RESERVATION_SCOPES,
    "catalog_manager": frozenset({"catalog:write", "dashboard:read"}),
    "analyst": frozenset({"inventory:warehouses", "inventory:read", "dashboard:read", "dashboard:warehouses", "orders:read"}),
    "logistics": frozenset({"inventory:warehouses", "inventory:read", "inventory:manage", "dashboard:read",
                            "dashboard:warehouses", "orders:read"}),
    "customer": frozenset({"orders:read", "orders:write"}),
    "service_account": frozenset(),
}
SERVICE_SCOPES = {
    "orders": frozenset({"inventory:read", "payments:write"}) | RESERVATION_SCOPES,
    "dashboard": frozenset({"inventory:dashboard"}),
}
LEGACY_SCOPES = {
    "viewer": frozenset(),
    "order_operator": frozenset({"inventory:warehouses", "orders:read", "orders:write", "inventory:read"}),
    "payment_operator": frozenset({"payments:read", "payments:write"}),
    "logistics_operator": frozenset({"inventory:warehouses", "inventory:read", "inventory:manage", "dashboard:read"}),
}
DASHBOARD_TOKEN_SECONDS = 60
logger = logging.getLogger("uvicorn.error")


@dataclass(frozen=True)
class Principal:
    subject: str
    role: str
    customer_id: int | None = None

    @property
    def canonical_role(self):
        return "logistics" if self.role == "logistics_operator" else self.role


def signing_key():
    key = os.getenv("AQUASAVE_JWT_SECRET", "")
    if len(key.encode()) < 32:
        logger.error("JWT signing key is missing or too short")
        raise HTTPException(503, "Authentication unavailable")
    return key


def token_lifetime(principal):
    return DASHBOARD_TOKEN_SECONDS if principal.role == "service_account" and principal.subject == "dashboard" else TOKEN_SECONDS


def issue_token(principal):
    if (principal.canonical_role not in ROLE_SCOPES
            or principal.role == "service_account" and principal.subject not in SERVICE_SCOPES):
        raise ValueError("Invalid token principal")
    now = int(time.time())
    claims = {
        "iss": ISSUER, "aud": AUDIENCE, "sub": principal.subject,
        "roles": [principal.canonical_role], "iat": now, "exp": now + token_lifetime(principal),
    }
    if principal.role == "customer":
        if type(principal.customer_id) is not int or not 1 <= principal.customer_id <= 2147483647:
            raise ValueError("Invalid customer principal")
        claims["customer_id"] = principal.customer_id
    if principal.role == "logistics_operator":
        # Preserve the narrower permissions of explicitly provisioned legacy accounts.
        claims["role"] = "logistics_operator"
    return jwt.encode(claims, signing_key(), algorithm="HS256")


def unauthorized():
    return HTTPException(401, "Valid credentials required", headers={"WWW-Authenticate": "Bearer"})


def authenticate(request):
    headers = request.headers.getlist("authorization")
    if len(headers) != 1:
        raise unauthorized()
    scheme, _, token = headers[0].partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 4096:
        raise unauthorized()
    try:
        claims = jwt.decode(
            token, signing_key(), algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE,
            options={"require": ["iss", "aud", "sub", "iat", "exp"]},
        )
        subject = claims["sub"]
        if not isinstance(subject, str) or not subject:
            raise unauthorized()
        roles = claims.get("roles")
        legacy_role = claims.get("role")
        if subject == "orders" and legacy_role == "orders_service" and (
                roles is None or roles == ["orders_service"]):
            roles = ["service_account"]
        if not isinstance(roles, list) or not roles or any(not isinstance(role, str) for role in roles):
            raise unauthorized()
        if roles == ["logistics"] and legacy_role == "logistics_operator":
            # Use canonical permissions only for a newly issued canonical token.
            # Existing logistics tokens retain their previous permissions.
            roles = ["logistics"] if claims.get("aqua_role_version") == 2 else ["logistics_operator"]
        legacy = len(roles) == 1 and roles[0] in LEGACY_SCOPES and legacy_role == roles[0]
        if not legacy and any(role not in ROLE_SCOPES for role in roles):
            raise unauthorized()
        if "service_account" in roles and (roles != ["service_account"] or subject not in SERVICE_SCOPES):
            raise unauthorized()
        valid_alias = (
            roles == ["logistics"] and legacy_role == "logistics_operator"
            or roles == ["service_account"] and subject == "orders" and legacy_role == "orders_service"
        )
        if legacy_role is not None and not (len(roles) == 1 and (legacy_role == roles[0] or valid_alias)):
            raise unauthorized()
        customer_id = claims.get("customer_id")
        if "customer" in roles and (
                roles != ["customer"] or type(customer_id) is not int or not 1 <= customer_id <= 2147483647):
            raise unauthorized()
        principal = Principal(subject, roles[0], customer_id if roles == ["customer"] else None)
        if (type(claims["iat"]) is not int or type(claims["exp"]) is not int
                or not 0 < claims["exp"] - claims["iat"] <= token_lifetime(principal)):
            raise unauthorized()
        request.state.jwt_roles = tuple(roles)
    except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError):
        raise unauthorized() from None
    return principal


def require_scope(request, scope):
    try:
        principal = authenticate(request)
        roles = request.state.jwt_roles
        scopes = SERVICE_SCOPES[principal.subject] if principal.role == "service_account" else set().union(
            *(ROLE_SCOPES.get(role, LEGACY_SCOPES.get(role, ())) for role in roles)
        )
        dashboard_inventory = (
            scope == "inventory:read" and "inventory:dashboard" in scopes
            and request.method == "GET" and request.url.path == "/v1/inventory"
        )
        if scope not in scopes and not dashboard_inventory:
            raise HTTPException(403, "Permission denied")
    except HTTPException as error:
        logger.warning("access_denied status=%s scope=%s", error.status_code, scope)
        raise
    return principal


async def graphql_policy(request: Request):
    """Apply the same HTTP GraphQL policy at the gateway and at Catalog."""
    if request.method == "POST":
        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media_type != "application/json":
            raise HTTPException(415, "Expected application/json")
        try:
            payload = await request.json()
        except (ValueError, RecursionError, UnicodeError):
            raise HTTPException(400, "Invalid GraphQL JSON") from None
        if not isinstance(payload, dict):
            raise HTTPException(400, "Expected a single GraphQL operation")
        query, operation_name = payload.get("query"), payload.get("operationName")
    else:
        query = request.query_params.get("query")
        operation_name = request.query_params.get("operationName")
        if query is None:
            return

    if not isinstance(query, str) or (operation_name is not None and not isinstance(operation_name, str)):
        raise HTTPException(400, "Invalid GraphQL operation")

    try:
        operation = get_operation_ast(parse(query, max_tokens=5000), operation_name)
    except (GraphQLError, RecursionError):
        raise HTTPException(400, "Invalid GraphQL document") from None
    if operation is None:
        raise HTTPException(400, "Select a single GraphQL operation")
    if operation.operation == OperationType.MUTATION:
        if request.method != "POST":
            raise HTTPException(405, "Mutations require POST", headers={"Allow": "POST"})
        require_scope(request, "catalog:write")
    elif operation.operation != OperationType.QUERY:
        raise HTTPException(400, "GraphQL subscriptions are unavailable")
    elif "authorization" in request.headers:
        try:
            authenticate(request)
        except HTTPException as error:
            logger.warning("access_denied status=%s scope=catalog:read", error.status_code)
            raise


def password_verifier(password, salt=None):
    if salt is None:
        salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return base64.urlsafe_b64encode(salt + digest).decode()


def check_credentials(username, password):
    try:
        accounts = json.loads(os.getenv("AQUASAVE_ACCOUNTS", "{}"))
        account = accounts.get(username, {})
        verifier = account.get("password", "")
        role = account.get("role")
        raw = base64.b64decode(verifier, altchars=b"-_", validate=True)
        if verifier and (len(raw) != 80 or not isinstance(role, str) or role not in ROLE_SCOPES and role not in LEGACY_SCOPES):
            raise ValueError
        salt = raw[:16] if verifier else bytes(16)
    except (AttributeError, TypeError, ValueError):
        logger.error("Invalid AquaSave account configuration")
        raise HTTPException(503, "Authentication unavailable") from None

    actual = password_verifier(password, salt)
    if not hmac.compare_digest(actual, verifier):
        logger.warning("access_denied status=401 scope=login")
        raise unauthorized()
    if role != "logistics_operator" and (role not in ROLE_SCOPES or role == "service_account"):
        raise HTTPException(403, "Account requires explicit role provisioning")
    customer_id = account.get("customer_id")
    if role == "customer" and (type(customer_id) is not int or not 1 <= customer_id <= 2147483647):
        raise HTTPException(403, "Account requires a customer identity")
    return Principal(username, role, customer_id if role == "customer" else None)
