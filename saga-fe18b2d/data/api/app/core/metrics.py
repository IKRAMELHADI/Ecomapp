import time

from prometheus_client import Counter, Gauge, Histogram

# Noms, libellé status_class et paliers repris des services d'Ikram : l'onglet Observabilité
# agrège tous les services avec les mêmes requêtes.
REQUESTS = Counter("aquasave_http_requests", "Appels reçus par l'API", ["method", "route", "status_class"])
LATENCY = Histogram("aquasave_http_request_duration_seconds", "Durée de réponse de l'API", ["method", "route"],
                    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10))
KPI_AGE = Gauge("aquasave_kpi_age_seconds", "Âge de la dernière mise à jour du KPI", ["table"])
READY = Gauge("aquasave_service_ready", "1 si l'API lit la table des KPI dans le lake, 0 sinon")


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
            REQUESTS.labels(request.method, path, f"{status // 100}xx").inc()
