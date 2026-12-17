import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from psycopg.errors import UniqueViolation

from app.core import config, db
from app.repositories import users
from app.security import tokens

logger = logging.getLogger("uvicorn.error")


def unauthorized():
    return HTTPException(401, "Valid credentials required", headers={"WWW-Authenticate": "Bearer"})


def issue(conn, user):
    refresh, refresh_hash = tokens.refresh_token()
    users.store_refresh(conn, refresh_hash, user["id"], config.REFRESH_DAYS)
    return {"access_token": tokens.access_token(user["username"], user["role"], user["customer_id"]),
            "refresh_token": refresh, "expires_in": config.ACCESS_SECONDS, "role": user["role"]}


def login(username, password):
    with db.connection() as conn:
        user = users.by_username(conn, username)
        valid = tokens.password_matches(password, user["password_hash"] if user else None)
        if not (user and valid and user["is_active"]):
            logger.warning("access_denied status=401 sub=%s method=POST path=/v1/auth/login", username)
            raise unauthorized()
        return issue(conn, user)


def refresh(token):
    # L'erreur est levée après la transaction : la révocation d'un jeton rejoué doit rester enregistrée.
    with db.connection() as conn, conn.transaction():
        row = users.take_refresh(conn, tokens.refresh_hash(token))
        if row is not None and row["revoked_at"] is not None:
            # Jeton déjà utilisé : il a pu être volé, toute la famille de jetons du compte est révoquée.
            users.revoke_all(conn, row["user_id"])
            logger.warning("refresh_reuse user_id=%s", row["user_id"])
        valid = row is not None and row["revoked_at"] is None and row["expires_at"] > datetime.now(timezone.utc)
        user = users.by_id(conn, row["user_id"]) if valid else None
        tokens_out = issue(conn, user) if user and user["is_active"] else None
    if tokens_out is None:
        raise unauthorized()
    return tokens_out


def logout(token):
    with db.connection() as conn, conn.transaction():
        users.take_refresh(conn, tokens.refresh_hash(token))


def create_user(username, password, role, customer_id=None):
    try:
        with db.connection() as conn, conn.transaction():
            users.create(conn, username, tokens.hash_password(password), role, customer_id)
    except UniqueViolation:
        raise HTTPException(409, "Account already exists") from None
    return {"username": username, "role": role, "customer_id": customer_id}


def assign_role(username, role):
    with db.connection() as conn, conn.transaction():
        user = users.by_username(conn, username)
        if user is None:
            raise HTTPException(404, "Unknown user")
        if user["role"] == "customer":
            raise HTTPException(409, "Customer accounts keep the customer role")
        users.set_role(conn, user["id"], role)
        # Les jetons de renouvellement portaient l'ancien rôle : la prochaine connexion prend le nouveau.
        users.revoke_all(conn, user["id"])
    return {"username": username, "role": role, "customer_id": None}


def seed_demo_accounts():
    if not config.DEMO_PASSWORD:
        return 0
    created = 0
    for role in config.DEMO_ROLES:
        with db.connection() as conn:
            if users.by_username(conn, role) is not None:
                continue
        try:
            create_user(role, config.DEMO_PASSWORD, role)
            created += 1
        except HTTPException:
            pass
    return created
