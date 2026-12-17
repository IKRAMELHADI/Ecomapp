import time
import uuid

import jwt

from app.core import config, db

DEMO = "demo-password-for-tests"


def login(client, username, password=DEMO):
    return client.post("/v1/auth/login", json={"username": username, "password": password})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def service_token(subject):
    now = int(time.time())
    return jwt.encode({"iss": config.ISSUER, "aud": config.AUDIENCE, "sub": subject, "roles": ["service_account"],
                       "iat": now, "exp": now + 60}, config.JWT_SECRET, algorithm="HS256")


def unique(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def test_demo_accounts_get_a_15_minute_token_with_the_shared_claims(client):
    for role in config.DEMO_ROLES:
        response = login(client, role)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        claims = jwt.decode(response.json()["access_token"], config.JWT_SECRET, algorithms=["HS256"],
                            issuer="aquasave-auth", audience="aquasave-api")
        assert (claims["sub"], claims["roles"], claims["exp"] - claims["iat"]) == (role, [role], 900)


def test_bad_password_and_unknown_user_are_refused_alike(client):
    assert login(client, "admin", "wrong-password").status_code == 401
    assert login(client, "nobody", "wrong-password").status_code == 401


def test_passwords_are_stored_with_bcrypt(client):
    with db.connection() as conn:
        stored = conn.execute("SELECT password_hash FROM auth.users WHERE username = 'admin'").fetchone()
    assert stored["password_hash"].startswith("$2b$12$")


def test_refresh_rotates_and_a_replayed_token_revokes_the_family(client):
    first = login(client, "analyst").json()["refresh_token"]
    second = client.post("/v1/auth/refresh", json={"refresh_token": first})
    assert second.status_code == 200
    renewed = second.json()["refresh_token"]
    assert renewed != first
    assert client.post("/v1/auth/refresh", json={"refresh_token": first}).status_code == 401
    assert client.post("/v1/auth/refresh", json={"refresh_token": renewed}).status_code == 401


def test_logout_revokes_the_refresh_token(client):
    refresh = login(client, "logistics").json()["refresh_token"]
    assert client.post("/v1/auth/logout", json={"refresh_token": refresh}).status_code == 204
    assert client.post("/v1/auth/refresh", json={"refresh_token": refresh}).status_code == 401


def test_profile_requires_a_valid_unexpired_token(client):
    assert client.get("/v1/auth/me").status_code == 401
    token = login(client, "catalog_manager").json()["access_token"]
    assert client.get("/v1/auth/me", headers=bearer(token)).json() == {
        "username": "catalog_manager", "role": "catalog_manager", "customer_id": None}
    now = int(time.time())
    expired = jwt.encode({"iss": config.ISSUER, "aud": config.AUDIENCE, "sub": "admin", "roles": ["admin"],
                          "iat": now - 1000, "exp": now - 100}, config.JWT_SECRET, algorithm="HS256")
    assert client.get("/v1/auth/me", headers=bearer(expired)).status_code == 401


def test_only_admin_creates_users_and_assigns_roles(client):
    admin = bearer(login(client, "admin").json()["access_token"])
    analyst = bearer(login(client, "analyst").json()["access_token"])
    username = unique("agent")
    body = {"username": username, "password": "a-long-password", "role": "analyst"}
    assert client.post("/v1/admin/users", json=body, headers=analyst).status_code == 403
    assert client.post("/v1/admin/users", json=body, headers=admin).status_code == 201
    assert client.post("/v1/admin/users", json=body, headers=admin).status_code == 409
    assert client.post("/v1/admin/roles", json={"username": username, "role": "logistics"}, headers=analyst).status_code == 403
    assert client.post("/v1/admin/roles", json={"username": username, "role": "logistics"}, headers=admin).status_code == 200
    token = login(client, username, "a-long-password").json()["access_token"]
    assert client.get("/v1/auth/me", headers=bearer(token)).json()["role"] == "logistics"


def test_customer_accounts_are_created_by_orders_only(client):
    username = unique("client")
    body = {"username": username, "password": "a-long-password", "customer_id": 4242}
    admin = bearer(login(client, "admin").json()["access_token"])
    assert client.post("/v1/internal/customers", json=body, headers=admin).status_code == 403
    assert client.post("/v1/internal/customers", json=body, headers=bearer(service_token("dashboard"))).status_code == 403
    assert client.post("/v1/internal/customers", json=body, headers=bearer(service_token("orders"))).status_code == 201
    claims = jwt.decode(login(client, username, "a-long-password").json()["access_token"], config.JWT_SECRET,
                        algorithms=["HS256"], audience="aquasave-api")
    assert (claims["roles"], claims["customer_id"]) == (["customer"], 4242)
    customer_role = {"username": username, "role": "admin"}
    assert client.post("/v1/admin/roles", json=customer_role, headers=admin).status_code == 409
