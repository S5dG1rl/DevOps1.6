# DevOps1.6

Version: v0.3.0 (26.11.26)

Проект: учёт гор, альпинистов, групп, восхождений и отчётов.
FastAPI + PostgreSQL, JWT-аутентификация, шифрование персональных данных.

Быстрый старт: `make setup`, `make migrate`, `make run`.
Проверка работоспособности: `curl http://localhost:8000/health`.

## Команды

| Команда | Назначение |
|---|---|
| `make` или `make help` | Показать список команд |
| `make setup` | Первоначальная настройка: venv, зависимости, копия `.env` |
| `make run` | Локальный запуск с автоперезагрузкой |
| `make test` | Тесты с покрытием и отчётами в `reports/` |
| `make quality` | ruff (линтер + формат) и bandit (SAST) |
| `make format` | Автоматическое форматирование кода |
| `make migrate` | Применение миграций БД (`alembic upgrade head`) |
| `make backup` | Резервная копия БД в `backups/` |
| `make restore` | Восстановление: `make restore FILE=backups/backup_XXX.sql` |
| `make verify` | Полный обязательный набор локальных проверок (`quality` + `test`) |
| `make up` | Собрать и поднять контейнерное окружение |
| `make down` | Остановить контейнеры (том с данными сохраняется) |
| `make container-check` | Полная автоматическая проверка контейнерного окружения |
| `make container-migrate` | Применить миграции в контейнере |
| `make container-backup` | Резервная копия БД из контейнера в `backups/` |
| `make container-restore` | Восстановление БД в контейнере: `FILE=backups/...sql` |
| `make container-reset` | Удалить контейнеры и том БД (данные теряются) |
| `make clean` | Удаление отчётов и кэшей |

> Контейнерные команды требуют установленных `docker.io` и `docker-compose`.
> На учебных серверах одновременно работают два способа развёртывания:
> служба systemd на порту 8000 (лаба 2) и контейнерное окружение на 127.0.0.1:8001 (лаба 4).

## Контейнерное окружение

| Файл | Назначение |
|---|---|
| `Dockerfile` | Рабочий образ: `base` (зависимости, кэш) → `app` (только файлы, стадия без базового образа) → `runtime` (собирается из `app` одним слоем) |
| `Dockerfile.test` | Образ проверок: те же зависимости + `requirements-dev.txt`, тесты, линтер и SAST. В рабочий образ не попадает |
| `docker-compose.yml` | Приложение и PostgreSQL: сеть, том, healthcheck, лимиты ресурсов |
| `scripts/container_check.sh` | Автоматическая проверка окружения (`make container-check`) |
| `.dockerignore` | Что не попадает в образ: секреты, git, кэши, данные |

### Зафиксированные запреты

- **`latest` запрещён** — базовый образ зафиксирован по тегу и digest, образ PostgreSQL — по digest.
- **Запуск от root запрещён** — в образе создан пользователь `app` (uid 1001), `USER app`.
- **Секреты в образе запрещены** — `.env` исключён в `.dockerignore`, настройки приходят переменными окружения.
- **Отключать healthcheck запрещено** — проверки есть у приложения и у БД, `depends_on` ждёт `service_healthy`.
- **Публиковать лишние порты запрещено** — порт БД наружу не публикуется, приложение доступно только на `127.0.0.1:8001`.

### Ограничения ресурсов

| Сервис | CPU | Память | Обоснование |
|---|---|---|---|
| `app` | 1.0 | 512 MB | uvicorn в один процесс, обработка запросов без тяжёлых вычислений |
| `db` | 1.0 | 512 MB | учебная БД с малыми объёмами; лимит не даёт вытеснить хост при 2 ГБ ОЗУ |

### Порядок запуска

1. Поднимается `db`, ждёт `pg_isready` и переходит в `healthy`.
2. Только после этого стартует `app` (`depends_on: condition: service_healthy`).
3. Миграции применяются отдельной командой `make container-migrate`.

## Окружение и секреты

- Все настройки читаются из `.env` (шаблон — `.env.example`).
- `.env` и `.env.test` в репозиторий **не попадают** (см. `.gitignore`).
- Строка подключения к БД задаётся переменной `DATABASE_URL` и читается
  и приложением, и Alembic — в `alembic.ini` учётных данных нет.
- Пароли, ключ шифрования и `JWT_SECRET_KEY` хранятся только в `.env`
  на сервере, права `600`.

## Логирование

Уровень задаётся переменной `LOG_LEVEL` (по умолчанию `INFO`).
Логи пишутся в stdout одной JSON-строкой: `ts`, `level`, `event`,
`request_id`, `operation`, `method`, `path`, `status`, `result`,
`duration_ms`. Пароли, токены, cookies и тела запросов не логируются.

```bash
docker compose -f docker-compose.deploy.yml logs -f app
```

Структурированные журналы и метрики описаны в [OBSERVABILITY.md](OBSERVABILITY.md).

## Отчёты проверок

`make quality` создаёт в `reports/`:

- `ruff.txt` — замечания линтера;
- `ruff-format.txt` — замечания по форматированию;
- `bandit.txt` — отчёт SAST в текстовом виде;
- `bandit.json` — тот же отчёт в машинночитаемом виде.

`make test` создаёт там же:

- `junit.xml` — результаты тестов;
- `coverage.xml` — покрытие в формате Cobertura;
- `htmlcov/index.html` — HTML-отчёт покрытия.

Порог покрытия — 40 %, задан в `pytest.ini` (`--cov-fail-under=40`).

## Миграции

```bash
make migrate                      # применить все миграции
alembic current                   # текущая версия схемы
alembic downgrade -1              # откатить одну миграцию
DATABASE_URL=... alembic upgrade head   # применить к другой БД
```

## Правила внесения изменений

1. Любое изменение начинается с задачи.
2. Запрещается отправлять изменения напрямую в `main`.
3. Каждая функция разрабатывается в отдельной ветке.
4. Перед запросом на слияние необходимо выполнить `make verify`.
5. Запрещено удалять тесты ради успешного прохождения проверок.
6. Запрещено отключать статический анализ и снижать пороги без согласования.
7. Секреты не должны попадать в репозиторий.
8. Файл `.env` хранится только локально.

## Пояснение к настройкам линтера (ruff.toml)

В проекте отключены правила `B008` и `DTZ011`. Это сделано не для ослабления CI, а по следующим причинам:
- `B008` (Depends в аргументах) конфликтует со стандартным и рекомендованным паттерном внедрения зависимостей в FastAPI.
- `DTZ011` (date.today) отключено, так как в предметной области (даты восхождений) не требуются часовые пояса, используются простые даты.

## CI (GitHub Actions)

Пайплайн `.github/workflows/ci.yml` запускается на push в `main`, на pull request и вручную.
Все проверки идут в **DinD**: `DOCKER_HOST` указывает на сервис `docker:dind`.

| Стадия | Что проверяет |
|---|---|
| Защита критических файлов | тесты не удалены, порог покрытия не снижен, анализаторы не ослаблены |
| Стиль и SAST | ruff, ruff format, bandit, hadolint — внутри контейнера |
| Поиск секретов | gitleaks; сборка падает при находке |
| Проверка зависимостей | pip-audit по `requirements.txt` |
| Тесты | pytest против отдельной БД PostgreSQL (`mountains_test`) |
| Миграции | `alembic upgrade head` и `alembic check` на чистой БД |
| Бэкап | `pg_dump`, удаление данных, восстановление, проверка строки |
| Контейнерная проверка | `scripts/container_check.sh` целиком |
| Сборка | образ с тегом по commit SHA |
| Анализ образа | trivy по файловой системе образа |
| Публикация | GHCR с тегом по commit SHA — только если все шаги выше прошли |

Слои и зависимости кэшируются через buildx (`type=gha`), отчёты сохраняются артефактом `reports`.

Критические файлы (тесты, `Makefile`, `pytest.ini`, `ruff.toml`, workflow) защищены двумя механизмами: `.github/CODEOWNERS` и проверкой `scripts/ci_guards.sh`.

## API Endpoints

| Метод | Путь | Назначение |
|-------|------|------------|
| GET | `/health` | Проверка работоспособности |
| GET | `/api/mountains` | Список гор |
| POST | `/api/mountains` | Создание горы |
| GET | `/api/climbers` | Список альпинистов |
| POST | `/api/climbers` | Создание альпиниста |
| GET | `/api/groups` | Список групп |
| POST | `/api/groups` | Создание группы |
| POST | `/api/groups/{id}/climbers` | Добавить альпиниста в группу |
| GET | `/api/ascents` | Список восхождений |
| POST | `/api/ascents` | Создание восхождения |
| POST | `/api/ascents/{id}/complete` | Завершить восхождение |
| POST | `/api/ascents/{id}/cancel` | Отменить восхождение |
| GET | `/api/reports` | Список отчётов |
| POST | `/api/reports` | Создание отчёта |

Интерактивная документация: `/docs` (OpenAPI).

## Схема данных

**Mountain** (Гора)
- id, name (unique), country, region, height_m, difficulty

**Climber** (Альпинист)
- id, full_name, email (unique), birth_date, experience_level, medical_clearance

**Group** (Группа)
- id, name (unique), description

**GroupClimber** (Участие в группе) — связь M:N
- group_id, climber_id, role

**Ascent** (Восхождение)
- id, mountain_id, group_id, route_name, status, start_date, end_date, notes

**Report** (Отчёт)
- id, ascent_id, report_type, title, summary

## Бизнес-правила

1. Высота горы должна быть больше 0
2. Дата окончания восхождения не может быть раньше даты начала
3. Нельзя завершить восхождение, если в группе нет участников
4. Отчёт можно создать только для завершённого восхождения
5. Уровень опыта альпиниста: beginner, intermediate, advanced, expert
6. Роль в группе: member, leader, instructor, medic
7. Тип отчёта: final, incident, medical

## CD: развёртывание (лабораторная №6)

Отдельное предэксплуатационное окружение на второй виртуальной машине.
Образ приходит из реестра и на сервере не пересобирается; настройки лежат
в .env и .env.deploy, а не в образе.

| Что | Где |
|---|---|
| Compose без сборки | `deploy/docker-compose.deploy.yml` |
| Развёртывание тега | `deploy/deploy.sh <tag>` |
| Проверка после деплоя | `deploy/check.sh <tag>` |
| Возврат версии | `deploy/rollback.sh` |
| Реестр | `192.168.204.10:5000` (registry:2 на первой ВМ) |
| Целевой сервер | `192.168.204.11`, каталог `/srv/devops16` |

### Команды (на целевом сервере VM2, в каталоге `/srv/devops16`)

```bash
cd /srv/devops16
bash deploy.sh v0.5.0    # развернуть тег
bash rollback.sh         # вернуть предыдущую версию
```

Скрипты лежат в `/srv/devops16` и запускаются от пользователя `devops2`:

```bash
sudo -u devops2 bash -c 'cd /srv/devops16 && bash deploy.sh v0.5.0'
```

### Что проверяется после развёртывания

1. контейнеры стали `healthy`;
2. `GET /health` отвечает `status=ok`;
3. `GET /version` возвращает тот тег, который разворачивали;
4. основной сценарий: `GET /api/mountains` отвечает 200.

Если хоть одна проверка упала, выпуск не считается успешным:
`.current_tag` не обновляется, версия остаётся прежней.

### Версия в приложении

`GET /version` возвращает:

```json
{"version": "0.5.0", "git_sha": "v0.5.0", "environment": "preproduction"}
```

`git_sha` приходит из переменной окружения, которую задаёт деплой, поэтому
видно, какая именно версия работает.

### CI и CD

В `ci.yml` добавлена джоба `deploy`: запускается вручную или по тегу `v*`,
требует подтверждения через GitHub Environment, ограничена группой
`deploy-preproduction` (одновременные развёртывания запрещены).
Джоба выполняется на self-hosted раннере `devops1-runner` (VM1): он в сети
целевого сервера и видит приватный адрес. При push тега `v*` CI публикует
образ с версионным тегом и автоматически разворачивает его на VM2.

### Что проверено

| Сценарий | Результат |
|---|---|
| Развёртывание v0.5.0 | healthy, версия совпала |
| Возврат на v0.4.0 | версия сменилась |
| `bash rollback.sh` | вернулась v0.5.0 |
| Неверный тег v9.9.9 | отказ: образа нет в реестре |
| Неверный пароль БД | отказ: контейнер не стал healthy |
## Управление конфигурацией (лабораторная №7)

Инфраструктура описана Ansible в каталоге `ansible/`: два окружения
(`development` на VM1 и `preproduction` на VM2), общие/окруженческие
переменные, секреты в Ansible Vault, роли `base`, `app` и `verify`.

| Что | Где |
|---|---|
| Inventory и группы | `ansible/inventory/hosts.yml` |
| Общие переменные | `ansible/group_vars/all.yml` |
| Переменные окружений | `ansible/group_vars/<env>/vars.yml` |
| Секреты (зашифрованы) | `ansible/group_vars/<env>/vault.yml` |
| Роли | `ansible/roles/base`, `app`, `verify` |
| Pipeline | `.github/workflows/infra.yml` (self-hosted runner) |

Запуск на control node (VM1, от `admin`; проект принадлежит `appuser`):

```bash
sudo bash -c 'cd /home/appuser/DevOps1.6/ansible && \
  ANSIBLE_VAULT_PASSWORD_FILE=/home/admin/.ansible/vault_pass \
  ansible-playbook site.yml --limit preproduction'
```

Или через self-hosted runner: `Actions → Infrastructure → Run workflow`.

Проверено: повторный запуск даёт `changed=0`; ручное изменение `.env`
восстанавливается повторным запуском; после настройки проверяются
`/health`, `/version` и `/api/mountains`.
<!-- demo change -->

## Наблюдаемость и диагностика (лабораторная №8)

В предэксплуатационном окружении развёрнуты Prometheus, Grafana и
node-exporter. Приложение отдаёт структурированные JSON-логи и метрики
`/metrics`; правила и дашборд лежат в `observability/`.

| Что | Где |
|---|---|
| Метрики приложения | `GET /metrics` |
| Журналы | `docker compose -f docker-compose.deploy.yml logs -f app` |
| Prometheus | `127.0.0.1:9090` на VM2 |
| Grafana | `127.0.0.1:3000` на VM2, `admin` / `admin` |
| Правила алертов | `observability/prometheus/alerts.yml` |
| Дашборд | `observability/grafana/dashboards/devops16.json` |
| Инструкция диагностики | [OBSERVABILITY.md](OBSERVABILITY.md) |

Итоговый выпуск `v0.6.0` проверяется через `/health`, `/version`,
`/metrics`, панель Grafana и правило Prometheus.
