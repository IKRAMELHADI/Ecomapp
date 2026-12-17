from datetime import datetime, timedelta, timezone

USER_SELECT = """SELECT u.id, u.username, u.password_hash, u.is_active, u.customer_id, r.name AS role
                 FROM auth.users u JOIN auth.user_roles ur ON ur.user_id = u.id
                 JOIN auth.roles r ON r.id = ur.role_id"""


def by_username(conn, username):
    return conn.execute(USER_SELECT + " WHERE u.username = %s", (username,)).fetchone()


def by_id(conn, user_id):
    return conn.execute(USER_SELECT + " WHERE u.id = %s", (user_id,)).fetchone()


def create(conn, username, password_hash, role, customer_id=None):
    user = conn.execute(
        "INSERT INTO auth.users (username, password_hash, customer_id) VALUES (%s, %s, %s) RETURNING id",
        (username, password_hash, customer_id)).fetchone()
    set_role(conn, user["id"], role)
    return user["id"]


def set_role(conn, user_id, role):
    # Un seul rôle par compte : l'interface et les jetons portent un rôle unique.
    conn.execute("DELETE FROM auth.user_roles WHERE user_id = %s", (user_id,))
    conn.execute("INSERT INTO auth.user_roles (user_id, role_id) SELECT %s, id FROM auth.roles WHERE name = %s",
                 (user_id, role))


def store_refresh(conn, token_hash, user_id, days):
    expires = datetime.now(timezone.utc) + timedelta(days=days)
    conn.execute("INSERT INTO auth.refresh_tokens (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
                 (token_hash, user_id, expires))


def take_refresh(conn, token_hash):
    """Révoque le jeton et renvoie sa ligne telle qu'elle était, verrouillée le temps de la transaction."""
    row = conn.execute("SELECT user_id, expires_at, revoked_at FROM auth.refresh_tokens WHERE token_hash = %s FOR UPDATE",
                       (token_hash,)).fetchone()
    if row and row["revoked_at"] is None:
        conn.execute("UPDATE auth.refresh_tokens SET revoked_at = now() WHERE token_hash = %s", (token_hash,))
    return row


def revoke_all(conn, user_id):
    conn.execute("UPDATE auth.refresh_tokens SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL",
                 (user_id,))
