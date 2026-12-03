"""Подключение FastAPI-приложения к служебной observability-инфраструктуре.

Автонормный слой интеграции с ``ss_instrumentation`` 1.0.0:
СС Мониторинг (TSAM, ``/actuator/health`` и ``/actuator/prometheus``),
СС Журналирование (TSLG, логи в Kafka), СС Трассировка (TSTR, OpenTelemetry)
и СС Аудит (TSAU, audit в Kafka).

Модуль рассчитан на размещение в образе ``aso9864/langflow-v2`` рядом с
site-packages ``langflow``: единственный импорт вне stdlib —
``ss_instrumentation`` (устанавливается из
``ss_instrumentation-1.0.0-py3-none-any.whl`` в этом же каталоге).
Логгер берётся через ``logging.getLogger`` (без лfx/langflow-зависимостей),
чтобы модуль не тянул приложение при проверке в Docker-сборке.

Все ключи — из переменных окружения: ``TSLG__*``, ``TSAU__*``, ``TSTR__*``,
``COMMON__*`` и флаги ``SKIP_TSLG``/``SKIP_TSAM``/``SKIP_TSTR``/``SKIP_TSAU``.
При ``SKIP_*=True`` для всех подсистем инициализация пропускается без
подключения к внешним сервисам и без импорта ``ss_instrumentation``.
"""

from __future__ import annotations

import logging
import os
import re
from typing import TYPE_CHECKING

from fastapi.routing import APIRoute, APIWebSocketRoute

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastapi import FastAPI


logger = logging.getLogger("ss_observability")

EXCLUDE_FROM_AUDIT = {
    "/health",
    "/actuator/health",
    "/actuator/prometheus",
    "/openapi.json",
    "/docs",
    "/docs/oauth2-redirect",
    "/redoc",
}
EXCLUDE_FROM_REQUEST_LOGS = {
    "/health",
    "/actuator/health",
    "/actuator/prometheus",
}
WRAPPED_NAME_ATTRIBUTES = (
    "__module__",
    "__name__",
    "__qualname__",
    "__doc__",
    "__annotations__",
)
TSAU_WRAPPED_ATTRIBUTE = "_wrapped_by_instrumentator"
# TSLG setup_logging выставляет INFO всем stdlib-логгерам, из-за чего
# SQLAlchemy начинает писать SQL в консоль даже при echo=False.
NOISY_LIBRARY_LOGGER_PREFIXES = (
    "sqlalchemy",
    "alembic",
    "aiokafka",
    "kafka",
    "asyncio",
)
TSAU_AUDIT_LOGGER_NAME = "ss_instrumentation.tsau_audit_1389"


class EndpointAccessLogFilter(logging.Filter):
    """Исключает служебные endpoints из access-логов uvicorn."""

    def __init__(self, excluded_paths: set[str]) -> None:
        super().__init__()
        self.excluded_paths = excluded_paths

    def filter(self, record: logging.LogRecord) -> bool:
        path = self._extract_path(record)
        if path is None:
            return True

        return path.split("?", 1)[0] not in self.excluded_paths

    def _extract_path(self, record: logging.LogRecord) -> str | None:
        args = getattr(record, "args", ())
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            return args[2]

        message = record.getMessage()
        match = re.search(r'"[A-Z]+ ([^ ]+) HTTP/', message)
        if match:
            return match.group(1)

        return None


def configure_request_log_filters() -> None:
    """Настраивает фильтрацию access-логов для служебных endpoints."""
    access_logger = logging.getLogger("uvicorn.access")
    if any(
        isinstance(log_filter, EndpointAccessLogFilter)
        for log_filter in access_logger.filters
    ):
        return

    access_logger.addFilter(EndpointAccessLogFilter(EXCLUDE_FROM_REQUEST_LOGS))


def _is_env_flag_enabled(name: str, *, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


def _is_all_instrumentation_skipped() -> bool:
    return all(
        _is_env_flag_enabled(name, default=True)
        for name in ("SKIP_TSLG", "SKIP_TSAM", "SKIP_TSTR", "SKIP_TSAU")
    )


def _is_audit_skipped() -> bool:
    return _is_env_flag_enabled("SKIP_TSAU", default=True)


def _is_noisy_library_logger(name: str) -> bool:
    return any(
        name == prefix or name.startswith(f"{prefix}.")
        for prefix in NOISY_LIBRARY_LOGGER_PREFIXES
    )


def silence_noisy_library_loggers() -> None:
    """Возвращает библиотечные логгеры на WARNING после TSLG/TSAU.

    `ss_instrumentation.journaling.setup_logging` обходит
    `Logger.manager.loggerDict` и ставит всем логгерам тот же уровень, что и
    корневому (по умолчанию INFO). После этого `sqlalchemy.engine` пишет каждый
    SQL-запрос в stdout, а TSAU — предупреждения с полями аудита на каждый
    запрос без JWT. Аудит в Kafka при этом не затрагивается.
    """
    for name in list(logging.Logger.manager.loggerDict):
        if _is_noisy_library_logger(name):
            logging.getLogger(name).setLevel(logging.WARNING)
    for prefix in NOISY_LIBRARY_LOGGER_PREFIXES:
        logging.getLogger(prefix).setLevel(logging.WARNING)
    logging.getLogger(TSAU_AUDIT_LOGGER_NAME).setLevel(logging.ERROR)


def _add_missing_route_endpoints(app: FastAPI) -> None:
    """Добавляет нейтральный endpoint lazy-роутам FastAPI.

    Новые версии FastAPI могут держать включённые роутеры как lazy-объекты
    без атрибута ``endpoint``; middleware instrumentation ломается на них
    раньше, чем успеет их пропустить.
    """
    for route in app.router.routes:
        if hasattr(route, "endpoint"):
            continue

        try:
            route.endpoint = None
        except Exception as exc:
            logger.warning(
                "Не удалось добавить совместимость для маршрута %r: %s", route, exc
            )


def _build_instrumentator_settings() -> object:
    """Создаёт настройки instrumentation и всегда включает TSAU audit v2."""
    from ss_instrumentation.settings import AppSettings

    settings = AppSettings()
    if settings.TSAU is not None:
        settings.TSAU.IS_AUDIT_MESSAGE_VERSION_V2 = True
        settings.TSAU.IGNORE_WARNINGS = True
    return settings


def init_ss_observability(
    app: FastAPI,
    *,
    readiness_callback: Callable[[], Awaitable[None]] | None = None,
) -> object | None:
    """Инициализирует TSAM/TSLG/TSTR/TSAU для FastAPI-приложения.

    Возвращает инструментатор или None, если все подсистемы отключены
    (``SKIP_*=True``). Подключает ``/actuator/health`` и
    ``/actuator/prometheus``.
    """
    if _is_all_instrumentation_skipped():
        logger.info("Инициализация observability пропущена: все подсистемы отключены.")
        return None

    from ss_instrumentation import Instrumentator

    instrumentator = Instrumentator(
        custom_settings=_build_instrumentator_settings()
    ).instrument(
        app,
        readiness_callback=readiness_callback,
    )
    _add_missing_route_endpoints(app)
    instrumentator.expose(app)
    silence_noisy_library_loggers()
    app.state.instrumentator = instrumentator
    logger.info("Инициализация observability через ss_instrumentation завершена.")
    return instrumentator


def setup_tsau(app: FastAPI) -> None:
    """Обёртывает API-маршруты приложения аудитом TSAU."""
    if _is_audit_skipped():
        logger.info("Настройка TSAU пропущена: аудит отключён в конфигурации.")
        return

    instrumentator = getattr(app.state, "instrumentator", None)
    if instrumentator is None:
        logger.info("Настройка TSAU пропущена: instrumentator не инициализирован.")
        return

    from ss_instrumentation.audit.enums import (
        AuditEventTypeV2,
        AuditSchemaType,
    )

    logger.info("Настройка TSAU для %s маршрутов.", len(app.routes))
    _add_missing_route_endpoints(app)
    for route in app.routes:
        if isinstance(route, APIWebSocketRoute):
            logger.info("Пропускаем WebSocket маршрут: %s", route.path)
            continue

        route_path = getattr(route, "path", None)
        if route_path in EXCLUDE_FROM_AUDIT:
            logger.info("Пропускаем служебный маршрут TSAU: %s", route_path)
            continue

        if not isinstance(route, APIRoute):
            logger.info("Пропускаем не-API маршрут: %s", route_path)
            continue

        if getattr(route.endpoint, TSAU_WRAPPED_ATTRIBUTE, False):
            continue

        original_endpoint = route.endpoint
        wrapped_endpoint = instrumentator.audit_route(
            schema_type=AuditSchemaType.AUTH_INTERNAL,
            event_type=str(AuditEventTypeV2.Execution.value),
        )(original_endpoint)
        for attr in WRAPPED_NAME_ATTRIBUTES:
            if hasattr(original_endpoint, attr):
                setattr(wrapped_endpoint, attr, getattr(original_endpoint, attr))
        setattr(wrapped_endpoint, TSAU_WRAPPED_ATTRIBUTE, True)
        route.endpoint = wrapped_endpoint
        logger.info("TSAU настроен для маршрута: %s", route_path)


def setup_ss_observability(
    app: FastAPI, *, readiness_callback: Callable[[], Awaitable[None]] | None = None
) -> None:
    """Инициализация observability + обёртка маршрутов аудитом TSAU.

    Точка входа для ``langflow.main.create_app`` — вызывать последней, после
    подключения всех роутеров.
    """
    if init_ss_observability(app, readiness_callback=readiness_callback) is None:
        return
    setup_tsau(app)
