from contextlib import asynccontextmanager

from fastapi import FastAPI

from payments.supervision import install
from payments.clients.postgres import create_pool
from payments.config import Settings
from payments.routers.errors import register_handlers
from payments.routers.payment import router


def create_app(settings: Settings | None = None):
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        pool = create_pool(settings)
        app.state.pool = pool
        pool.open()
        try:
            yield
        finally:
            pool.close()

    app = FastAPI(title="AquaSave Payments", version="0.1.0", lifespan=lifespan,
                  description="Simulateur EUR local avec authentification JWT Gateway.")
    install(app)
    register_handlers(app)
    app.include_router(router)
    from api_contract import describe
    original_openapi = app.openapi
    app.openapi = lambda: describe(original_openapi(), "payments")
    return app
