from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
import httpx
from pymongo import timeout
from pymongo.errors import PyMongoError
from starlette.concurrency import run_in_threadpool
from strawberry.fastapi import GraphQLRouter

from services.security import graphql_policy
from services.telemetry import install_telemetry

from .schema import schema
from .shopping import shop
from .storage import connect, ensure_indexes, products_collection


@asynccontextmanager
async def lifespan(app):
    with connect() as client:
        app.state.products = products_collection(client)
        await run_in_threadpool(ensure_indexes, app.state.products)
        telemetry = app.state.telemetry
        telemetry.start("aquasave-catalog")
        # Client du modèle de l'assistant d'achat, s'il est configuré (SHOPPING_MODEL_*).
        async with httpx.AsyncClient(timeout=httpx.Timeout(10, connect=3), trust_env=False) as client:
            app.state.client = client
            try:
                yield
            finally:
                await telemetry.close()


async def context(request: Request):
    return {"products": request.app.state.products, "telemetry": request.app.state.telemetry}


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


app.add_api_route("/assistant/shopping", shop, methods=["POST"])
install_telemetry(app, ready)
