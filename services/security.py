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
ROLE_SCOPES = {
    "viewer": frozenset(),
    "catalog_manager": frozenset({"catalog:write"}),
    "order_operator": frozenset({"orders:read", "orders:write"}),
    "logistics_operator": frozenset({"inventory:read", "inventory:write"}),
    "payment_operator": frozenset({"payments:read", "payments:write"}),
    "orders_service": frozenset({"inventory:read", "inventory:write", "payments:write"}),
}
logger = logging.getLogger("uvicorn.error")


@dataclass(frozen=True)
class Principal:
    subject: str
    role: str


def signing_key():
    key = os.getenv("AQUASAVE_JWT_SECRET", "")
    if len(key.encode()) < 32:
        logger.error("JWT signing key is missing or too short")
        raise HTTPException(503, "Authentication unavailable")
    return key


def issue_token(principal):
    now = int(time.time())
    return jwt.encode({
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": principal.subject,
        "role": principal.role,
        "iat": now,
        "exp": now + TOKEN_SECONDS,
    }, signing_key(), algorithm="HS256")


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
            options={"require": ["iss", "aud", "sub", "role", "iat", "exp"]},
        )
        role = claims["role"]
        subject = claims["sub"]
        if (not isinstance(role, str) or role not in ROLE_SCOPES or not subject
                or type(claims["iat"]) is not int or type(claims["exp"]) is not int
                or not 0 < claims["exp"] - claims["iat"] <= TOKEN_SECONDS):
            raise unauthorized()
    except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError):
        raise unauthorized() from None
    return Principal(subject, role)


def require_scope(request, scope):
    try:
        principal = authenticate(request)
        if scope not in ROLE_SCOPES[principal.role]:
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
        if verifier and (len(raw) != 80 or not isinstance(role, str) or role not in ROLE_SCOPES):
            raise ValueError
        salt = raw[:16] if verifier else bytes(16)
    except (AttributeError, TypeError, ValueError):
        logger.error("Invalid AquaSave account configuration")
        raise HTTPException(503, "Authentication unavailable") from None

    actual = password_verifier(password, salt)
    if not hmac.compare_digest(actual, verifier):
        logger.warning("access_denied status=401 scope=login")
        raise unauthorized()
    return Principal(username, role)
