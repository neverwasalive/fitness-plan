"""Метрики для Prometheus. Назви http_* спільні для всіх сервісів проєкту:
панель у Grafana розрізняє сервіси за міткою job."""

import time

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

_requests = Counter("http_requests_total", "HTTP-запити", ["method", "path", "status"])
_duration = Histogram("http_request_duration_seconds", "Час відповіді", ["method", "path"])

_auth_events = Counter("auth_events_total", "Входи та реєстрації", ["event"])
registered = _auth_events.labels("registered")
login_ok = _auth_events.labels("login_ok")
login_failed = _auth_events.labels("login_failed")

_SKIP = {"/metrics", "/health"}


def setup(app: FastAPI) -> None:
    @app.middleware("http")
    async def measure(request: Request, call_next):
        if request.url.path in _SKIP:
            return await call_next(request)
        started = time.perf_counter()
        status = 500  # лишиться, якщо обробник впаде з винятком
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            # Беремо шаблон маршруту, а не адресу: інакше кожен випадковий
            # URL створював би новий часовий ряд.
            route = request.scope.get("route")
            path = route.path if route else "unmatched"
            _requests.labels(request.method, path, status).inc()
            _duration.labels(request.method, path).observe(time.perf_counter() - started)

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
