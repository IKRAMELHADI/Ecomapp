from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError
from starlette.concurrency import run_in_threadpool
from strawberry.fastapi import GraphQLRouter

from services.security import graphql_policy

from .schema import schema
from .storage import connect, ensure_indexes, products_collection


@asynccontextmanager
async def lifespan(app):
    with connect() as client:
        app.state.products = products_collection(client)
        await run_in_threadpool(ensure_indexes, app.state.products)
        yield


async def context(request: Request):
    return {"products": request.app.state.products}


app = FastAPI(title="AquaSave Catalog Service", lifespan=lifespan)
app.include_router(
    GraphQLRouter(schema, context_getter=context, subscription_protocols=()),
    prefix="/graphql",
    dependencies=[Depends(graphql_policy)],
)


@app.get("/health")
def health(request: Request):
    try:
        request.app.state.products.database.command("ping")
    except PyMongoError:
        return JSONResponse({"status": "degraded"}, status_code=503)
    return {"status": "ok"}
