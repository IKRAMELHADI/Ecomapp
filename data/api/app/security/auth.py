import logging

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer

from app.core import config

log = logging.getLogger("dashboard.security")
bearer = HTTPBearer(auto_error=False)


def refuse(status, user, action, reason):
    log.warning("refus %s utilisateur=%s action=%s motif=%s", status, user or "inconnu", action, reason)
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    raise HTTPException(status, detail="authentification requise" if status == 401 else "rôle non autorisé", headers=headers)


def decode(credentials, action):
    try:
        claims = jwt.decode(
            credentials.credentials, config.JWT_SECRET, algorithms=["HS256"], issuer=config.JWT_ISSUER,
            audience=config.JWT_AUDIENCE, options={"require": ["iss", "aud", "sub", "roles", "exp"]},
        )
    except jwt.PyJWTError as e:
        refuse(401, None, action, type(e).__name__)
    if not isinstance(claims["roles"], list):
        refuse(401, claims["sub"], action, "roles n'est pas une liste")
    return claims


def optional_token(request: Request, credentials=Depends(bearer)):
    # Route ouverte : un visiteur passe sans jeton, mais un jeton envoyé doit être valide.
    if credentials is None:
        return None
    return decode(credentials, f"{request.method} {request.url.path}")


def require_role(*allowed):
    def check(request: Request, credentials=Depends(bearer)):
        action = f"{request.method} {request.url.path}"
        if credentials is None:
            refuse(401, None, action, "jeton absent")
        claims = decode(credentials, action)
        if not set(claims["roles"]) & set(allowed):
            refuse(403, claims["sub"], action, f"roles={','.join(map(str, claims['roles']))}")
        return claims

    return check
