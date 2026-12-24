# Наблюдаемость и диагностика DevOps1.6

Документ описывает, как устроена наблюдаемость предэксплуатационного окружения
на VM2 и что делать при типовых сбоях.

## 1. Что где работает

На VM2 в проекте `devops16-deploy` работают:

| Сервис | Адрес на VM2 | Назначение |
|---|---|---|
| `app` | `127.0.0.1:8081` | приложение и `/metrics` |
| `db` | внутри сети `backend` | PostgreSQL |
| `prometheus` | `127.0.0.1:9090` | сбор метрик и проверка правил |
| `grafana` | `127.0.0.1:3000` | графическая панель |
| `node-exporter` | внутри сети `backend` | метрики VM2 |

Prometheus и Grafana слушают только `127.0.0.1`. С Windows к ним подключаются
через SSH-туннель:

```bash
ssh -i /c/Users/Administrator/Documents/deepseek-harness/default-workspace/.ssh/dsh_ed25519 \
  -L 3000:127.0.0.1:3000 \
  -L 9090:127.0.0.1:9090 \
  admin@192.168.204.11
```

После этого:

- Grafana: `http://127.0.0.1:3000`, логин `admin`, пароль `admin`;
- Prometheus: `http://127.0.0.1:9090`.

## 2. Метрики приложения

Метрики отдаёт `GET /metrics`:

| Метрика | Что показывает |
|---|---|
| `app_http_requests_total{method,path,status}` | количество запросов по методу, шаблону пути и коду ответа |
| `app_http_request_duration_seconds_bucket` | гистограмма времени ответа |
| `app_health_status` | 1 — `/health` успешен, 0 — ошибка |
| `app_info{version,environment,git_sha}` | информация о версии |
| `app_ascents_completed_total` | предметная метрика: завершённые восхождения |

Инфраструктурные метрики собирает `node-exporter`: CPU, память, диск и сеть VM2.

## 3. Структурированные журналы

Приложение пишет JSON в stdout. Каждая запись содержит:

```json
{
  "ts": "2026-12-24T09:00:00+00:00",
  "level": "INFO",
  "logger": "app.main",
  "event": "http_request",
  "message": "http_request",
  "request_id": "3f2c...",
  "operation": "GET /api/mountains",
  "method": "GET",
  "path": "/api/mountains",
  "status": 200,
  "result": "ok",
  "duration_ms": 12.4
}
```

Пароли, токены, cookies и тела запросов в журнал не пишутся. Для связи запросов
используется `X-Request-ID`: если клиент его прислал, значение сохраняется, иначе
генерируется новое.

Смотреть журналы:

```bash
cd /srv/devops16
docker compose -f docker-compose.deploy.yml logs -f app
```

## 4. Панель и правила

Grafana автоматически получает дашборд `DevOps1.6 — наблюдаемость` из
`observability/grafana/dashboards/devops16.json`. На нём:

- доступность приложения;
- запросы в секунду;
- ошибки 5xx;
- p95 времени ответа;
- состояние `/health`;
- CPU, память, диск;
- gauge-панели CPU и памяти (круговые/дуговые индикаторы);
- завершённые восхождения.

Правила Prometheus лежат в `observability/prometheus/alerts.yml`:

| Алерт | Условие |
|---|---|
| `AppDown` | `up{job="app"} == 0` больше 1 минуты |
| `AppUnhealthy` | `app_health_status == 0` больше 1 минуты |
| `High5xxRate` | доля ошибок 5xx больше 5% |
| `HighLatencyP95` | p95 больше 1 секунды |

Сработавшие правила видны в Prometheus → **Alerts**.

## 5. Диагностика и восстановление

Все команды ниже выполняются на VM2 под `devops2` (без `sudo`). Если открыт
`admin`, добавь `sudo`.

| Симптом | Что проверить | Как восстановить |
|---|---|---|
| `/health` возвращает 503 | `curl http://127.0.0.1:8081/health`, метрика `app_health_status`, логи `health_check` | проверить `docker compose ps`; поднять БД `docker compose -f docker-compose.deploy.yml up -d db`; перезапустить приложение |
| Неверная конфигурация | логи `http_request`/`health_check`, `docker compose config` | исправить `.env`/`.env.deploy` или запустить Ansible: `ansible-playbook site.yml --limit preproduction` |
| Нехватка места | `df -h`, `node_filesystem_avail_bytes` в Grafana | удалить старые логи/образы/отчёты; перезапустить затронутые сервисы |
| Контейнер перезапускается | `docker ps -a`, `docker inspect devops16-deploy-app-1 --format '{{.RestartCount}}'`, `logs` | найти причину в логах; исправить конфигурацию или откатиться |
| Превышение памяти | `docker stats`, `docker inspect ... OOMKilled`, график памяти | увеличить лимит в compose или откатить версию |
| Ошибка новой версии | `/version`, логи, `app_http_requests_total{status=~"5.."}` | `bash rollback.sh` |
| Нарушение прав | `docker exec devops16-deploy-app-1 id`, `ls -l /srv/devops16` | вернуть владельца `devops2`/права; повторно применить Ansible |
| Порт занят | `ss -ltnp \| grep 8081`, `docker compose ps` | остановить мешающий процесс, перезапустить compose |
| Ошибка healthcheck | `docker inspect --format '{{json .State.Health}}' devops16-deploy-app-1` | посмотреть причину, исправить конфигурацию/БД |
| Утечка секрета | `docker compose logs app \| grep -Ei 'password|token|secret'` (должно быть пусто) | отозвать/ротировать секрет, убрать логирование, перезапустить |

## 6. Итоговое изменение

Итоговый выпуск `v0.6.0` добавляет:

- структурированные JSON-журналы;
- `/metrics` и Prometheus-метрики;
- предметную метрику завершённых восхождений;
- Prometheus, Grafana, node-exporter;
- дашборд и правила обнаружения проблем;
- эту инструкцию диагностики.

Порядок выпуска: ветка → локальные проверки → PR → CI → образ → тег `v0.6.0` →
deploy на VM2 → проверка `/health`, `/version`, `/metrics` и Grafana.
