import logging
import time

from fastapi import FastAPI

from app.core import config
from app.routers import dashboard

logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(levelname)s %(name)s %(message)s")
logging.Formatter.converter = time.gmtime

if len(config.JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET absente ou trop courte (32 caractères minimum)")

app = FastAPI(title="API Dashboard", version="1.0.0")
app.include_router(dashboard.router)
