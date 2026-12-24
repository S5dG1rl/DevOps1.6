"""Метрики Prometheus для приложения."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

# HTTP-метрики. В path подставляем шаблон маршрута, а не сырой URL,
# чтобы не плодить высокую кардинальность (например, /api/mountains/42).
HTTP_REQUESTS = Counter(
    "app_http_requests_total",
    "Количество HTTP-запросов приложения",
    ["method", "path", "status"],
)
HTTP_REQUEST_DURATION = Histogram(
    "app_http_request_duration_seconds",
    "Длительность HTTP-запросов приложения в секундах",
    ["method", "path"],
)

# Состояние приложения: 1 — /health успешен, 0 — проверка не удалась.
APP_HEALTH = Gauge(
    "app_health_status",
    "Состояние приложения по результату /health: 1=ok, 0=error",
)

# Информационная метрика о версии: удобно для дашбордов и проверок.
APP_INFO = Gauge(
    "app_info",
    "Информация о версии приложения",
    ["version", "environment", "git_sha"],
)

# Предметная метрика: количество завершённых восхождений.
ASCENTS_COMPLETED = Counter(
    "app_ascents_completed_total",
    "Количество завершённых восхождений",
)
