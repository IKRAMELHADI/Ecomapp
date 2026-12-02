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


def require_role(*allowed):
    def check(request: Request, credentials=Depends(bearer)):
        action = f"{request.method} {request.url.path}"
        if credentials is None:
            refuse(401, None, action, "jeton absent")
        try:
            claims = jwt.decode(
                credentials.credentials, config.JWT_SECRET, algorithms=["HS256"], options={"require": ["sub", "roles", "exp"]}
            )
        except jwt.PyJWTError as e:
            refuse(401, None, action, type(e).__name__)
        if not isinstance(claims["roles"], list):
            refuse(401, claims["sub"], action, "roles n'est pas une liste")
        if not set(claims["roles"]) & set(allowed):
            refuse(403, claims["sub"], action, f"roles={','.join(map(str, claims['roles']))}")
        return claims

    return check
