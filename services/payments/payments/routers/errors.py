"""Problem responses never echo raw requests, keys, SQL, credentials or tracebacks."""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from psycopg import Error, InterfaceError, OperationalError
from psycopg.errors import InsufficientPrivilege, UndefinedColumn, UndefinedTable
from psycopg_pool import PoolClosed, PoolTimeout, TooManyRequests
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from payments.services.payment import PaymentConflict, PaymentNotFound

logger = logging.getLogger(__name__)


def problem(request: Request, status: int, title: str, detail: str, headers=None, **extra):
    return JSONResponse(status_code=status, media_type="application/problem+json", headers=headers,
                        content={"type": "about:blank", "title": title, "status": status,
                                 "detail": detail, "instance": request.url.path, **extra})


def register_handlers(app: FastAPI):
    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        fields = [{"field": ".".join(map(str, item["loc"])), "reason": item["type"]}
                  for item in error.errors()]
        return problem(request, 422, "Données invalides", "Corriger les champs indiqués.", errors=fields)

    @app.exception_handler(PaymentConflict)
    async def conflict(request, error):
        return problem(request, 409, "Conflit de paiement", str(error))

    @app.exception_handler(PaymentNotFound)
    async def missing(request, error):
        return problem(request, 404, "Paiement introuvable", "Ce paiement n'existe pas.")

    async def unavailable(request, error):
        logger.warning("Payments database unavailable (SQLSTATE=%s)", getattr(error, "sqlstate", None))
        return problem(request, 503, "Service indisponible", "Les paiements sont temporairement indisponibles.")

    for kind in (OperationalError, InterfaceError, PoolTimeout, PoolClosed, TooManyRequests,
                 InsufficientPrivilege, UndefinedColumn, UndefinedTable):
        app.add_exception_handler(kind, unavailable)

    @app.exception_handler(Error)
    async def database_failure(request, error):
        logger.error("Payments database failure (SQLSTATE=%s)", error.sqlstate)
        return problem(request, 500, "Erreur interne", "Le paiement n'a pas pu être traité.")

    @app.exception_handler(HTTPException)
    async def http_error(request, error):
        return problem(request, error.status_code, "Erreur HTTP", "Route ou méthode indisponible.", headers=error.headers)

    @app.exception_handler(Exception)
    async def unexpected(request, error):
        logger.error("Unexpected Payments failure")
        return problem(request, 500, "Erreur interne", "Le paiement n'a pas pu être traité.")
