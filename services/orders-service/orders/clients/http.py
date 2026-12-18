"""Bounded calls with safe retries and one circuit breaker per dependency."""
import threading
from aquasave_runtime import bearer
import time
import httpx2 as httpx

from orders.services.errors import DependencyUnavailable


class CircuitBreaker:
    def __init__(self, threshold=3, cooldown=5, clock=time.monotonic):
        self.threshold, self.cooldown, self.clock = threshold, cooldown, clock
        self.failures, self.open_until, self.probing = 0, 0, False
        self.lock = threading.Lock()

    def run(self, operation):
        with self.lock:
            if self.failures >= self.threshold:
                if self.clock() < self.open_until or self.probing:
                    raise DependencyUnavailable()
                self.probing = True
        try:
            result = operation()
        except DependencyUnavailable:
            with self.lock:
                self.failures += 1
                self.probing = False
                if self.failures >= self.threshold:
                    self.open_until = self.clock() + self.cooldown
            raise
        else:
            with self.lock:
                self.failures, self.open_until, self.probing = 0, 0, False
            return result


class HttpClient:
    def __init__(self, base_url):
        self.client = httpx.Client(base_url=base_url.rstrip("/"), follow_redirects=False,
                                  timeout=httpx.Timeout(3, connect=1, pool=1),
                                  limits=httpx.Limits(max_connections=5))
        self.breaker = CircuitBreaker()
        self.bulkhead = threading.BoundedSemaphore(5)

    def post(self, path, body=None, key=None, correlation_id=None):
        return self.send("POST", path, body, key, correlation_id)

    def get(self, path, params=None):
        return self.send("GET", path, params=params)

    def send(self, method, path, body=None, key=None, correlation_id=None, params=None):
        def operation():
            if not self.bulkhead.acquire(timeout=1):
                raise DependencyUnavailable()
            try:
                for _ in range(2):
                    try:
                        headers = {"Idempotency-Key": key} if key else {}
                        if path != "/graphql":
                            headers["Authorization"] = bearer("orders", ["service_account"])
                        if correlation_id:
                            headers["X-Correlation-ID"] = str(correlation_id)
                        response = self.client.request(method, path, json=body, params=params, headers=headers)
                        if response.status_code not in (429, 500, 502, 503, 504):
                            return response
                    except (httpx.NetworkError, httpx.TimeoutException, httpx.ProtocolError):
                        pass
                raise DependencyUnavailable()
            finally:
                self.bulkhead.release()
        return self.breaker.run(operation)

    def close(self):
        self.client.close()
