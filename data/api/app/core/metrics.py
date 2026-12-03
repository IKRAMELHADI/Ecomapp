import time

from prometheus_client import Counter, Gauge, Histogram

REQUESTS = Counter("market_http_requests", "Appels reçus par l'API", ["method", "route", "status"])
LATENCY = Histogram("market_http_request_duration_seconds", "Durée de réponse de l'API", ["method", "route"])
KPI_AGE = Gauge("market_kpi_age_seconds", "Âge de la dernière mise à jour du KPI", ["table"])


async def record(request, call_next):
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        # Le modèle de route et non l'URL : une valeur par route, quels que soient les paramètres.
        route = request.scope.get("route")
        path = route.path if route else "autre"
        if path != "/metrics":
            LATENCY.labels(request.method, path).observe(time.perf_counter() - start)
            REQUESTS.labels(request.method, path, str(status)).inc()
