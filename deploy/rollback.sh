#!/bin/bash
# Ручной возврат предыдущей версии.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f .previous_tag ]; then
    echo "ОШИБКА: нет предыдущей версии (.previous_tag)" >&2
    exit 1
fi

PREV=$(cat .previous_tag)
echo "== откат на $PREV =="
exec bash deploy.sh "$PREV"
