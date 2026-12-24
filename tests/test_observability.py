from __future__ import annotations

import json
import logging

from app.logging_config import JsonFormatter


def test_json_log_contains_required_fields():
    record = logging.LogRecord(
        name="app.main",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="http_request",
        args=(),
        exc_info=None,
    )
    record.event = "http_request"
    record.operation = "GET /health"
    record.method = "GET"
    record.path = "/health"
    record.status = 200
    record.result = "ok"
    record.duration_ms = 1.5
    record.request_id = "test-request-123"

    payload = json.loads(JsonFormatter().format(record))

    assert payload["event"] == "http_request"
    assert payload["level"] == "INFO"
    assert payload["operation"] == "GET /health"
    assert payload["status"] == 200
    assert payload["result"] == "ok"
    assert payload["request_id"] == "test-request-123"
    assert "ts" in payload


def test_metrics_endpoint_exposes_application_metrics(client):
    health = client.get("/health")
    assert health.status_code == 200

    response = client.get("/metrics")
    assert response.status_code == 200
    assert "app_http_requests_total" in response.text
    assert "app_http_request_duration_seconds_bucket" in response.text
    assert "app_health_status" in response.text
    assert "app_ascents_completed_total" in response.text


def test_request_id_is_returned_in_header(client):
    response = client.get("/version")
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID")


def test_provided_request_id_is_preserved(client):
    response = client.get("/version", headers={"X-Request-ID": "test-request-123"})
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID") == "test-request-123"
