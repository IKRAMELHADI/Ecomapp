"""Inscription d'un client : Commandes enregistre le client, puis demande à Auth de créer son compte."""
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from psycopg.errors import UniqueViolation
from pydantic import ValidationError

from orders.clients.business import AccountExists
from orders.clients.runtime import get_runtime
from orders.routers.order import errors, method_error, problem
from orders.schemas.order import CustomerRegistration


@csrf_exempt
@errors
def register(request):
    if request.method != "POST":
        return method_error(request, "POST")
    try:
        data = CustomerRegistration.model_validate_json(request.body).model_dump()
    except ValidationError:
        return problem(request, 422, "Données d’inscription invalides.")
    runtime = get_runtime()
    try:
        # L'appel à Auth se fait dans la transaction : si le compte est refusé, le client n'est pas gardé.
        with runtime.pool.connection() as connection, connection.transaction():
            customer = connection.execute(
                "INSERT INTO orders.customers (name,email) VALUES (%s,%s) RETURNING id",
                (data["username"], data["email"].lower()),
            ).fetchone()
            runtime.auth.create_customer(data["username"], data["password"], customer["id"])
    except (UniqueViolation, AccountExists):
        return problem(request, 409, "Un compte utilise déjà ces coordonnées.")
    return JsonResponse({"customer_id": customer["id"], "username": data["username"]}, status=201)
