"""Prometheus metrics and OpenTelemetry tracing shared by AquaSave services."""

import json
import logging
import os
from time import perf_counter

from fastapi.responses import Response
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanKind, Status, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from strawberry.extensions import SchemaExtension


logger = logging.getLogger("uvicorn.error")
propagation = TraceContextTextMapPropagator()
HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"}


class Telemetry:
    def __init__(self):
        self.provider = None
        self.tracer = trace.get_tracer("aquasave")
        self.registry = CollectorRegistry()
        self.requests = Counter(
            "aquasave_http_requests_total", "Completed HTTP requests", ("status_class",),
            registry=self.registry,
        )
        for status in ("1xx", "2xx", "3xx", "4xx", "5xx", "other"):
            self.requests.labels(status)
        self.latency = Histogram(
            "aquasave_http_request_duration_seconds", "HTTP request duration",
            buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
            registry=self.registry,
        )
        self.ready = Gauge(
            "aquasave_service_ready", "Service can reach its required dependencies",
            registry=self.registry,
        )
        self.graphql = Counter(
            "aquasave_graphql_operations_total", "Executed GraphQL operations",
            ("operation", "outcome"), registry=self.registry,
        )

        for operation in ("query", "mutation", "unknown"):
            for outcome in ("ok", "error"):
                self.graphql.labels(operation, outcome)

    def start(self, service):
        if not (os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")):
            return
        self.provider = TracerProvider(resource=Resource.create({"service.name": service}))
        self.provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(timeout=3)))
        self.tracer = self.provider.get_tracer("aquasave")

    async def close(self):
        if self.provider is not None:
            await run_in_threadpool(self.provider.shutdown)


class ObserveHTTP:
    def __init__(self, app, owner):
        self.app = app
        self.owner = owner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in {"/health", "/metrics", "/observability/summary"}:
            await self.app(scope, receive, send)
            return
        telemetry = self.owner.state.telemetry
        started = perf_counter()
        method = scope.get("method", "")
        if method not in HTTP_METHODS:
            method = "OTHER"
        status = 500
        with telemetry.tracer.start_as_current_span(
            method, kind=SpanKind.SERVER, context=propagation.extract(Headers(scope=scope)),
            record_exception=False, set_status_on_exception=False,
        ) as span:
            async def observe_response(message):
                nonlocal status
                if message["type"] == "http.response.start":
                    status = message["status"]
                    if span.is_recording():
                        trace_id = f"{span.get_span_context().trace_id:032x}"
                        message = {**message, "headers": [*message.get("headers", []),
                                                          (b"x-trace-id", trace_id.encode())]}
                await send(message)

            try:
                await self.app(scope, receive, observe_response)
            finally:
                status_class = f"{status // 100}xx" if 100 <= status <= 599 else "other"
                telemetry.requests.labels(status_class).inc()
                telemetry.latency.observe(perf_counter() - started)
                route = getattr(scope.get("route"), "path", None)
                if route:
                    span.update_name(f"{method} {route}")
                    span.set_attribute("http.route", route)
                span.set_attribute("http.request.method", method)
                span.set_attribute("http.response.status_code", status)
                if status >= 500:
                    span.set_status(Status(StatusCode.ERROR))
                if status >= 400:
                    trace_id = f"{span.get_span_context().trace_id:032x}" if span.is_recording() else None
                    logger.info(json.dumps({"event": "http_error", "route": route,
                                            "status": status, "trace_id": trace_id}))


def install_telemetry(app, readiness):
    app.state.telemetry = Telemetry()
    app.add_middleware(ObserveHTTP, owner=app)

    @app.get("/metrics", include_in_schema=False)
    async def metrics():
        telemetry = app.state.telemetry
        telemetry.ready.set(int(await readiness()))
        return Response(generate_latest(telemetry.registry), headers={"Content-Type": CONTENT_TYPE_LATEST})


class ObserveGraphQL(SchemaExtension):
    def on_operation(self):
        context = self.execution_context.context or {}
        telemetry = context.get("telemetry")
        if telemetry is None:
            yield
            return
        with telemetry.tracer.start_as_current_span(
            "GraphQL operation", record_exception=False, set_status_on_exception=False,
        ) as span:
            operation = "unknown"
            outcome = "error"
            try:
                yield
                result = self.execution_context.result
                outcome = "ok" if result is not None and not result.errors else "error"
            finally:
                if self.execution_context.graphql_document is not None:
                    try:
                        operation = self.execution_context.operation_type.value
                    except RuntimeError:
                        pass
                span.update_name(f"GraphQL {operation}")
                span.set_attribute("graphql.operation.type", operation)
                if outcome == "error":
                    span.set_status(Status(StatusCode.ERROR))
                telemetry.graphql.labels(operation, outcome).inc()
