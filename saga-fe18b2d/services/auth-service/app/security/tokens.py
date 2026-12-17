import hashlib
import logging
import secrets
import time

import bcrypt
import jwt
from fastapi import HTTPException, Request

from app.core import config

logger = logging.getLogger("uvicorn.error")
# Empreinte factice : une connexion avec un identifiant inconnu prend le même temps qu'un mauvais mot de passe.
DUMMY_HASH = bcrypt.hashpw(b"aquasave", bcrypt.gensalt()).decode()


def hash_password(password):
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def password_matches(password, password_hash):
    return bcrypt.checkpw(password.encode(), (password_hash or DUMMY_HASH).encode())


def access_token(username, role, customer_id=None):
    now = int(time.time())
    claims = {"iss": config.ISSUER, "aud": config.AUDIENCE, "sub": username, "roles": [role],
              "iat": now, "exp": now + config.ACCESS_SECONDS}
    if role == "customer":
        claims["customer_id"] = customer_id
    return jwt.encode(claims, config.JWT_SECRET, algorithm="HS256")


def refresh_token():
    token = secrets.token_urlsafe(32)
    return token, refresh_hash(token)


def refresh_hash(token):
    return hashlib.sha256(token.encode()).digest()


def deny(status, request, reason, subject="-"):
    logger.warning("access_denied status=%s sub=%s method=%s path=%s reason=%s",
                   status, subject, request.method, request.url.path, reason)
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    raise HTTPException(status, "Valid credentials required" if status == 401 else "Permission denied", headers=headers)


def claims(request: Request):
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        deny(401, request, "jeton absent")
    try:
        data = jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"], issuer=config.ISSUER,
                          audience=config.AUDIENCE, options={"require": ["iss", "aud", "sub", "roles", "iat", "exp"]})
    except jwt.InvalidTokenError as error:
        deny(401, request, type(error).__name__)
    roles = data["roles"]
    if (not isinstance(roles, list) or not roles or any(role not in config.ROLES for role in roles)
            or not 0 < data["exp"] - data["iat"] <= config.ACCESS_SECONDS):
        deny(401, request, "rôles ou durée invalides", data.get("sub", "-"))
    return data


def require_admin(request: Request):
    data = claims(request)
    if data["roles"] != ["admin"]:
        deny(403, request, f"roles={','.join(data['roles'])}", data["sub"])
    return data


def require_provisioner(request: Request):
    data = claims(request)
    if data["roles"] != ["service_account"] or data["sub"] not in config.CUSTOMER_PROVISIONERS:
        deny(403, request, f"roles={','.join(data['roles'])}", data["sub"])
    return data
