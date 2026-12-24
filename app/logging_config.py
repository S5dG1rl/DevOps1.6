"""Структурированные JSON-логи приложения."""

from __future__ import annotations

import contextvars
import json
import logging
import os
import sys
from datetime import datetime, timezone

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)

DEFAULT_LEVEL = "INFO"

# Поля, которые middleware и обработчики добавляют через extra=.
EXTRA_FIELDS = (
    "event",
    "operation",
    "method",
    "path",
    "status",
    "result",
    "duration_ms",
    "error_type",
)


class JsonFormatter(logging.Formatter):
    """Сериализует запись лога в одну JSON-строку.

    В лог не попадают тело запроса, заголовки Authorization/Cookie и
    переменные окружения с секретами: только перечисленные поля.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", None) or "log",
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None) or request_id_var.get(),
        }
        for field in EXTRA_FIELDS:
            if field == "event":
                continue
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        elif record.exc_text:
            payload["exception"] = record.exc_text

        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    """Настраивает корневой логгер: уровень из LOG_LEVEL, вывод в stdout.

    stdout выбран осознанно: под systemd сообщения попадают в journald,
    а в контейнере — в поток логов Docker.
    """
    level_name = os.getenv("LOG_LEVEL", DEFAULT_LEVEL).upper()
    level = getattr(logging, level_name, logging.INFO)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(level)
