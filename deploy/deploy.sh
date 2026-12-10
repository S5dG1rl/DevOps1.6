#!/bin/bash
# Развёртывание конкретного тега в предэксплуатационном окружении.
# Образ только скачивается из реестра; на сервере ничего не собирается.
set -euo pipefail
cd "$(dirname "$0")"

TAG=${1:?usage: deploy.sh <tag>}
REGISTRY=${REGISTRY:-192.168.204.10:5000}
export IMAGE="${IMAGE:-${REGISTRY}/devops16-app:${TAG}}"
export GIT_SHA="${TAG}"
export APP_VERSION="${APP_VERSION:-${TAG#v}}"

echo "== скачиваем образ $IMAGE =="
if ! docker pull "$IMAGE"; then
    echo "ОШИБКА: образ $IMAGE не найден в реестре" >&2
    exit 1
fi

if [ -f .current_tag ] && [ "$(cat .current_tag)" != "$TAG" ]; then
    cp .current_tag .previous_tag
    echo "== предыдущая версия: $(cat .previous_tag) =="
fi

echo "== поднимаем БД =="
docker compose -f docker-compose.deploy.yml up -d db

echo "== ждём готовности БД =="
for _ in $(seq 1 60); do
    id=$(docker compose -f docker-compose.deploy.yml ps -q db 2>/dev/null || true)
    if [ -n "$id" ]; then
        state=$(docker inspect -f '{{.State.Health.Status}}' "$id" 2>/dev/null || echo none)
        [ "$state" = "healthy" ] && break
    fi
    sleep 1
done

echo "== применяем миграции =="
docker compose -f docker-compose.deploy.yml run --rm app alembic upgrade head

echo "== поднимаем приложение =="
docker compose -f docker-compose.deploy.yml up -d --remove-orphans

echo "== ждём состояние healthy =="
for _ in $(seq 1 60); do
    id=$(docker compose -f docker-compose.deploy.yml ps -q app 2>/dev/null || true)
    if [ -n "$id" ]; then
        state=$(docker inspect -f '{{.State.Health.Status}}' "$id" 2>/dev/null || echo none)
        [ "$state" = "healthy" ] && break
    fi
    sleep 1
done
state=$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose -f docker-compose.deploy.yml ps -q app)" 2>/dev/null || echo none)
if [ "$state" != "healthy" ]; then
    echo "ОШИБКА: контейнер не стал healthy (state=$state)" >&2
    exit 1
fi

echo "== проверки после развёртывания =="
bash check.sh "$TAG"

echo "$TAG" > .current_tag
echo "== развёрнуто: $TAG =="
