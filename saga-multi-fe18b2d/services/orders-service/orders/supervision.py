import time
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET
from orders.clients.runtime import get_runtime
from aquasave_runtime import Telemetry, authorize

telemetry = Telemetry("orders")


@require_GET
def probe(request):
    if request.path == "/health":
        return JsonResponse({"status": "ok"})
    metrics = request.path == "/metrics"
    ok = telemetry.probe(get_runtime().pool, metrics)
    if metrics:
        return HttpResponse(telemetry.render(), content_type="text/plain; version=0.0.4; charset=utf-8")
    return JsonResponse({"ready": ok}, status=200 if ok else 503)


def guard(get_response):
    def middleware(request):
        if request.path in ("/health","/metrics","/ready","/openapi.json"):
            return get_response(request)
        start = time.perf_counter()
        # Inscription publique : le client n'a pas encore de jeton.
        if request.path == "/v1/customers" or (request.method == "GET" and request.path.startswith("/v1/availability/")):
            response = get_response(request)
            telemetry.observe(response.status_code, start)
            return response
        identity = {}
        error = authorize([request.headers.get("Authorization","")], "orders", request.method, identity=identity,
                          path=request.path)
        request.auth_customer_id = identity.get("customer_id")
        request.auth_roles = identity.get("roles", [])
        if error:
            response = JsonResponse({"status": error}, status=error)
            if error == 401:
                response["WWW-Authenticate"] = "Bearer"
        else:
            response = get_response(request)
        telemetry.observe(response.status_code, start)
        return response
    return middleware
