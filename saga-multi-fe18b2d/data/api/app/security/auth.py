import logging
import time

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer

from app.core import config

log = logging.getLogger("dashboard.security")
bearer = HTTPBearer(auto_error=False)
# Jeton du compte technique : court et signé à chaque appel, donc ni cache ni renouvellement. Les services appelés
# refusent un jeton de plus de 900 s.
SERVICE_TOKEN_SECONDS = 60


def refuse(status, user, action, reason):
    log.warning("refus %s utilisateur=%s action=%s motif=%s", status, user or "inconnu", action, reason)
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    raise HTTPException(status, detail="authentification requise" if status == 401 else "rôle non autorisé", headers=headers)


def decode(credentials, action):
    try:
        claims = jwt.decode(
            credentials.credentials, config.JWT_SECRET, algorithms=["HS256"], issuer=config.JWT_ISSUER,
            audience=config.JWT_AUDIENCE, options={"require": ["iss", "aud", "sub", "roles", "iat", "exp"]},
        )
    except jwt.PyJWTError as e:
        refuse(401, None, action, type(e).__name__)
    if not isinstance(claims["roles"], list) or not all(isinstance(role, str) for role in claims["roles"]):
        refuse(401, claims["sub"], action, "roles n'est pas une liste")
    return claims


def service_token():
    # Signé avec la clé partagée, comme Commandes : l'appel à Stock ne dépend pas de la gateway.
    now = int(time.time())
    claims = {"iss": config.JWT_ISSUER, "aud": config.JWT_AUDIENCE, "sub": "dashboard", "roles": ["service_account"],
              "iat": now, "exp": now + SERVICE_TOKEN_SECONDS}
    return jwt.encode(claims, config.JWT_SECRET, algorithm="HS256")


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
