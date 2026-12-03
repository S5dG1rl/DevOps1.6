# syntax=docker/dockerfile:1
#
# Рабочий образ приложения. Тесты и инструменты проверок живут
# в Dockerfile.test и в этот образ не попадают.

FROM python:3.13-slim@sha256:e48f59cdba69a3cbd9ed2cf0f348d90d45a8d350d98134cf1070bc106ee9ed90 AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir --no-compile -r requirements.txt

# Стадия без базового образа: только файлы приложения.
# Нужна, чтобы рабочий образ забрал их ОДНИМ слоем, а не пятью.
FROM scratch AS app

COPY --chown=1001:1001 app /app/app
COPY --chown=1001:1001 static /app/static
COPY --chown=1001:1001 templates /app/templates
COPY --chown=1001:1001 alembic /app/alembic
COPY --chown=1001:1001 alembic.ini /app/alembic.ini

FROM base AS runtime

RUN groupadd --system --gid 1001 app \
    && useradd --system --uid 1001 --gid app --home-dir /app --shell /usr/sbin/nologin app

COPY --from=app --chown=1001:1001 /app/ /app/

USER 1001:1001

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=3s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"]

STOPSIGNAL SIGTERM

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*", "--timeout-graceful-shutdown", "5"]
