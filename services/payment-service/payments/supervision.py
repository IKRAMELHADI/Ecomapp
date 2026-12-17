import time
from fastapi import Request
from fastapi.responses import JSONResponse, Response
from aquasave_runtime import Telemetry, authorize


def install(app):
    telemetry = Telemetry("payments")

    @app.get("/health", include_in_schema=False)
    def health():
        return {"status": "ok"}

    @app.get("/ready", include_in_schema=False)
    def ready():
        ok = telemetry.probe(app.state.pool)
        return JSONResponse({"ready": ok}, status_code=200 if ok else 503)

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        telemetry.probe(app.state.pool, metrics=True)
        return Response(telemetry.render(), media_type="text/plain; version=0.0.4")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.url.path in ("/health","/ready","/metrics","/openapi.json","/docs","/redoc"):
            return await call_next(request)
        start = time.perf_counter()
        error = authorize(request.headers.getlist("authorization"), "payments", request.method)
        status = 500
        try:
            if error:
                response = JSONResponse({"status":error}, status_code=error,
                    headers={"WWW-Authenticate":"Bearer"} if error == 401 else {})
            else:
                response = await call_next(request)
            status = response.status_code
            return response
        finally:
            telemetry.observe(status, start)
