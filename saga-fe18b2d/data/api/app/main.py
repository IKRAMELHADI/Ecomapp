import logging
import time

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core import config, metrics
from app.routers import dashboard, recommendations
from app.routers import metrics as metrics_route

logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(levelname)s %(name)s %(message)s")
logging.Formatter.converter = time.gmtime

if len(config.JWT_SECRET) < 32:
    raise RuntimeError("AQUASAVE_JWT_SECRET absente ou trop courte (32 caractères minimum)")

app = FastAPI(title="API Dashboard", version="1.0.0")
app.middleware("http")(metrics.record)


# Format d'erreur commun de la plateforme, celui d'Orders, Payments et Inventory (contracts/openapi).
def problem(request, status, detail, headers=None):
    body = {"type": "about:blank", "title": "Erreur de l'API Dashboard", "status": status, "detail": detail,
            "instance": request.url.path}
    return JSONResponse(body, status_code=status, headers=headers, media_type="application/problem+json")


@app.exception_handler(HTTPException)
async def http_error(request, error):
    return problem(request, error.status_code, error.detail, error.headers)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, error):
    return problem(request, 422, "paramètre mal formé ou hors bornes")


app.include_router(dashboard.router)
app.include_router(recommendations.router)
app.include_router(metrics_route.router)
