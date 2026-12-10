#!/bin/bash
# Проверка работающего релиза: контейнеры, служебный адрес, версия, основной сценарий.
set -euo pipefail
cd "$(dirname "$0")"

EXPECTED=${1:?usage: check.sh <tag>}
BASE=${BASE:-http://127.0.0.1:8081}

fail() { echo "ОШИБКА: $1" >&2; exit 1; }

echo "== health =="
health=$(curl -fsS -m 5 "$BASE/health") || fail "адрес /health недоступен"
echo "  $health"
echo "$health" | grep -q '"status":"ok"' || fail "health не ok"

echo "== version =="
version=$(curl -fsS -m 5 "$BASE/version") || fail "адрес /version недоступен"
echo "  $version"
echo "$version" | grep -q "\"git_sha\":\"$EXPECTED\"" || fail "работает не $EXPECTED: $version"

echo "== основной сценарий =="
curl -fsS -m 5 "$BASE/api/mountains" >/dev/null || fail "GET /api/mountains не работает"

echo "OK: health, version=$EXPECTED, основной сценарий работают"
