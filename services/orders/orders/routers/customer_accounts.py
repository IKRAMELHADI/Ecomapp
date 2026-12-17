"""Private identity endpoints for Gateway, on the same database as Orders."""

from hashlib import scrypt
from hmac import compare_digest
import json
import re
from secrets import token_bytes

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from psycopg.errors import UniqueViolation

from orders.clients.runtime import get_runtime
from orders.routers.order import errors, method_error, problem


def verifier(password, salt):
    return scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)


def credentials(request, registration=False):
    data = json.loads(request.body)
    expected = {"username", "password", "email"} if registration else {"username", "password"}
    if not isinstance(data, dict) or set(data) != expected or any(not isinstance(v, str) for v in data.values()):
        raise ValueError
    username, password = data["username"], data["password"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,63}", username) or not 1 <= len(password) <= 256:
        raise ValueError
    if registration:
        if len(password) < 12 or len(data["email"]) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", data["email"]):
            raise ValueError
    return data


@csrf_exempt
@errors
def register(request):
    if request.method != "POST":
        return method_error(request, "POST")
    try:
        data = credentials(request, registration=True)
    except ValueError:
        return problem(request, 422, "Données d’inscription invalides.")
    salt = token_bytes(16)
    digest = verifier(data["password"], salt)
    try:
        with get_runtime().pool.connection() as connection, connection.transaction():
            customer = connection.execute(
                "INSERT INTO orders.customers (name,email) VALUES (%s,%s) RETURNING id",
                (data["username"], data["email"]),
            ).fetchone()
            connection.execute(
                "INSERT INTO orders.customer_accounts (username,customer_id,salt,verifier) VALUES (%s,%s,%s,%s)",
                (data["username"], customer["id"], salt, digest),
            )
    except UniqueViolation:
        return problem(request, 409, "Un compte utilise déjà ces coordonnées.")
    return JsonResponse({"customer_id": customer["id"]}, status=201)


@csrf_exempt
@errors
def login(request):
    if request.method != "POST":
        return method_error(request, "POST")
    try:
        data = credentials(request)
    except ValueError:
        return problem(request, 401, "Identifiants invalides.")
    with get_runtime().pool.connection() as connection:
        row = connection.execute(
            "SELECT customer_id,salt,verifier FROM orders.customer_accounts WHERE username=%s",
            (data["username"],),
        ).fetchone()
    actual = verifier(data["password"], row["salt"] if row else bytes(16))
    if not compare_digest(actual, row["verifier"] if row else bytes(64)) or row is None:
        return problem(request, 401, "Identifiants invalides.")
    return JsonResponse({"customer_id": row["customer_id"]})
