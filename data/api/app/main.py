import logging
import time

from fastapi import FastAPI

from app.core import config, metrics
from app.routers import dashboard, recommendations
from app.routers import metrics as metrics_route

logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(levelname)s %(name)s %(message)s")
logging.Formatter.converter = time.gmtime

if len(config.JWT_SECRET) < 32:
    raise RuntimeError("AQUASAVE_JWT_SECRET absente ou trop courte (32 caractères minimum)")

app = FastAPI(title="API Dashboard", version="1.0.0")
app.middleware("http")(metrics.record)
app.include_router(dashboard.router)
app.include_router(recommendations.router)
app.include_router(metrics_route.router)
