from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
import httpx
from pymongo import timeout
from pymongo.errors import PyMongoError
from starlette.concurrency import run_in_threadpool
from strawberry.fastapi import GraphQLRouter

from catalog.clients.events import Publisher
from catalog.core.db import connect, ensure_indexes, products_collection
from catalog.core.telemetry import install_telemetry
from catalog.routers import shopping
from catalog.routers.graphql import schema
from catalog.security.auth import graphql_policy


@asynccontextmanager
async def lifespan(app):
    with connect() as client:
        app.state.products = products_collection(client)
        await run_in_threadpool(ensure_indexes, app.state.products)
        app.state.events = Publisher()
        telemetry = app.state.telemetry
        telemetry.start("aquasave-catalog")
        # Client du modèle de l'assistant d'achat, s'il est configuré (SHOPPING_MODEL_*).
        async with httpx.AsyncClient(timeout=httpx.Timeout(10, connect=3), trust_env=False) as client:
            app.state.client = client
            try:
                yield
            finally:
                await run_in_threadpool(app.state.events.close)
                await telemetry.close()


async def context(request: Request):
    state = request.app.state
    return {"products": state.products, "telemetry": state.telemetry, "events": state.events}


app = FastAPI(title="AquaSave Catalog Service", lifespan=lifespan)
app.include_router(
    GraphQLRouter(schema, context_getter=context, subscription_protocols=()),
    prefix="/graphql",
    dependencies=[Depends(graphql_policy)],
)


def mongo_ready():
    try:
        with timeout(2.5):
            app.state.products.database.command("ping")
    except PyMongoError:
        return False
    return True


async def ready():
    return await run_in_threadpool(mongo_ready)


@app.get("/health")
async def health():
    if not await ready():
        return JSONResponse({"status": "degraded"}, status_code=503)
    return {"status": "ok"}


app.include_router(shopping.router)
install_telemetry(app, ready)
