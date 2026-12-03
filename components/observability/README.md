# SS Observability (TSLG/TSAU/TSTR/TSAM) для aso9864/langflow-v2

Подключает backend langflow (FastAPI) в образе `aso9864/langflow-v2` к
служебной инфраструктуре через `ss_instrumentation` 1.0.0:

- **TSAM** (1406) — мониторинг: `/actuator/health` и `/actuator/prometheus`;
- **TSLG** (1404) — журналирование: логи приложения в Kafka;
- **TSTR** (1412) — трассировка: OpenTelemetry → OTLP collector;
- **TSAU** (1389) — аудит: audit-события API в Kafka (v2-схема).

## Состав каталога

```
observability/
├── ss_observability.py                  # автономный слой (без импортов lfx/langflow)
├── ss_instrumentation-1.0.0-py3-none-any.whl
├── install_in_image.py                  # установка в /app/.venv + патч langflow/main.py
└── README.md
```

## Укладка в Docker-образ

В `Dockerfile` (после установки зависимостей, до `CMD`):

```dockerfile
COPY components/observability/ /tmp/observability/
RUN uv run python3 /tmp/observability/install_in_image.py
```

`install_in_image.py`:

1. ставит wheel: `uv pip install /tmp/observability/ss_instrumentation-1.0.0-py3-none-any.whl`;
2. кладёт `ss_observability.py` в site-packages рядом с `langflow`;
3. патчит `langflow/main.py`: в конец `create_app()` (перед `return app`)
   добавляет `setup_ss_observability(app)` + импорт в начале файла.

Патч идемпотентен: повторный запуск не дублирует строки.

## Переменные окружения

| Переменная | Обязательна | Описание |
|---|---|---|
| `SKIP_TSLG` | нет (`True`) | `False` — включить СС Журналирование |
| `SKIP_TSAM` | нет (`True`) | `False` — включить СС Мониторинг (`/actuator/*`) |
| `SKIP_TSTR` | нет (`True`) | `False` — включить СС Трассировку |
| `SKIP_TSAU` | нет (`True`) | `False` — включить СС Аудит |
| `COMMON__RIS_CODE` | при включённом ≥1 | код RIS |
| `COMMON__PROJECT_CODE` | нет | код проекта (напр. `PCAP`) |
| `COMMON__SERVICE_CODE` | при включённом ≥1 | код сервиса (напр. `KIB-OS-681`) |
| `COMMON__APP_NAME` | при включённом ≥1 | имя приложения |
| `COMMON__NAMESPACE` | при включённом ≥1 | namespace K8s |
| `COMMON__POD_NAME` | при включённом ≥1 | имя пода |
| `TSLG__PROJECT_CODE` | при `SKIP_TSLG=False` | код проекта |
| `TSLG__BOOTSTRAP_SERVERS` | при `SKIP_TSLG=False` | Kafka brokers, запятые |
| `TSLG__TOPIC` | при `SKIP_TSLG=False` | топик логов |
| `TSLG__LOG_LEVEL` | нет (`INFO`) | уровень |
| `TSLG__SSL_CAFILE` / `TSLG__SSL_CERTFILE` / `TSLG__SSL_KEYFILE` | при `SKIP_TSLG=False` | пути к мTLS-сертификатам Kafka (обязательны при включённом TSLG, валидируются при старте) |
| `TSAU__PROJECT_CODE` | при `SKIP_TSAU=False` | код проекта |
| `TSAU__BOOTSTRAP_SERVERS` | при `SKIP_TSAU=False` | Kafka brokers |
| `TSAU__TOPIC` | при `SKIP_TSAU=False` | топик аудита |
| `TSAU__IS_AUDIT_MESSAGE_VERSION_V2` | нет (`True` — выставляется кодом) | v2-схема аудита |
| `TSAU__IP_NEARBY_NODE` / `TSAU__IP_RECIPIENT` | при `SKIP_TSAU=False` | IP ноды/пода K8s |
| `TSAU__SSL_CAFILE` / `TSAU__SSL_CERTFILE` / `TSAU__SSL_KEYFILE` | при `SKIP_TSAU=False` | мTLS-сертификаты Kafka (обязательны при включённом TSAU) |
| `TSTR__PROJECT_CODE` | при `SKIP_TSTR=False` | код проекта |
| `TSTR__COLLECTOR_ENDPOINT` | при `SKIP_TSTR=False` | OTLP endpoint, напр. `http://otel-collector:4317` |

Все `SKIP_*` по умолчанию `True` → локальный запуск без инфраструктурных
ключей работает без изменений. Для включения достаточно снять нужный флаг
(и передать `COMMON__*` + `TS?*__*`).

Пример для IFT (как в `langflow-ci-configs/resources/cib/IFT/cib-langflow.values.yaml`):

```yaml
SKIP_TSLG: "False"
SKIP_TSAM: "False"
SKIP_TSTR: "True"
SKIP_TSAU: "False"
COMMON__RIS_CODE: "3814"
COMMON__PROJECT_CODE: "PCAP"
COMMON__SERVICE_CODE: "KIB-OS-681"
TSLG__BOOTSTRAP_SERVERS: "iftslg-kfc006lk.test.vtb.ru:9092,..."
TSLG__TOPIC: tslg-app-logs
TSLG__SSL_CAFILE: "/app/crt/tslg-kafka/ca.crt"
TSLG__SSL_CERTFILE: "/app/crt/tslg-kafka/tls.crt"
TSLG__SSL_KEYFILE: "/app/crt/tslg-kafka/tls.key"
TSAU__BOOTSTRAP_SERVERS: "iftsau-kfc004lk.test.vtb.ru:9092,..."
TSAU__TOPIC: "audit-v2"
TSAU__SSL_CAFILE: "/app/crt/tsau-kafka/ca.crt"
TSAU__SSL_CERTFILE: "/app/crt/tsau-kafka/tls.crt"
TSAU__SSL_KEYFILE: "/app/crt/tsau-kafka/tls.key"
TSTR__COLLECTOR_ENDPOINT: http://pcap-otel-collector:4317
```

## Поведение

- `create_app()` → `setup_ss_observability(app)` последней, после всех
  роутеров: аудит TSAU покрывает все API-маршруты (кроме health/actuator/
  docs), метрики TSAM — все запросы.
- При недоступных Kafka/collector запросы **не роняются**: ошибки
  подключения пишутся в лог (ERROR), приложение продолжает работать
  (проверено E2E).
- Токен EPA, `EPA__*` и `VLLM_*` (Tyk-компоненты из `../` каталога) —
  отдельно, на этот слой не влияют.
