"""Настройки MCP search/fetch из переменных окружения MCP__* (и legacy MCP_*)."""

from __future__ import annotations

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class McpSettings(BaseSettings):
    """Параметры подключения к удалённому MCP API (search / fetch).

    Все секреты и URL берутся только из окружения (правило §1.12),
    в UI компонентов не выводятся. Поддерживаются имена вида ``MCP__*``
    и исторические имена ``MCP_*`` / ``MCP_EPA__*``.
    """

    model_config = SettingsConfigDict(env_prefix="", extra="ignore", populate_by_name=True)

    # URL MCP API (для prod — URL Tyk до Sorokin MCP).
    mcp_api_base: str = Field(
        default="",
        validation_alias=AliasChoices("MCP__API_BASE", "MCP_API_BASE"),
    )
    # Статический ключ X-API-Key (dev, если MCP__EPA_AUTH=false).
    mcp_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices("MCP__API_KEY", "MCP_API_KEY"),
    )
    # Пути методов MCP относительно MCP__API_BASE (начинаются с /).
    mcp_search_path: str = Field(
        default="/api/search",
        validation_alias=AliasChoices("MCP__SEARCH_PATH", "MCP_SEARCH_PATH"),
    )
    mcp_fetch_path: str = Field(
        default="/api/fetch",
        validation_alias=AliasChoices("MCP__FETCH_PATH", "MCP_FETCH_PATH"),
    )
    # HTTP-таймауты одного MCP search/fetch, секунды.
    mcp_search_timeout_seconds: float = Field(
        default=20.0,
        ge=1.0,
        validation_alias=AliasChoices(
            "MCP__SEARCH_TIMEOUT_SECONDS",
            "MCP_SEARCH_TIMEOUT_SECONDS",
        ),
    )
    mcp_fetch_timeout_seconds: float = Field(
        default=30.0,
        ge=1.0,
        validation_alias=AliasChoices(
            "MCP__FETCH_TIMEOUT_SECONDS",
            "MCP_FETCH_TIMEOUT_SECONDS",
        ),
    )
    # true — MCP__API_BASE = URL Tyk; Bearer через EPA (MCP__EPA__* + EPA__BASE_URL).
    mcp_epa_auth: bool = Field(
        default=False,
        validation_alias=AliasChoices("MCP__EPA_AUTH", "MCP_EPA_AUTH"),
    )
    # Проверка TLS-сертификата Tyk/MCP.
    mcp_ssl_verify: bool = Field(
        default=True,
        validation_alias=AliasChoices("MCP__SSL_VERIFY", "MCP_SSL_VERIFY"),
    )
    # Сервисный ТУЗ MCP для EPA client_credentials (отдельный от EPA__CLIENT_ID).
    mcp_epa_client_id: str = Field(
        default="",
        validation_alias=AliasChoices(
            "MCP__EPA__CLIENT_ID",
            "MCP__EPA_CLIENT_ID",
            "MCP_EPA__CLIENT_ID",
            "MCP__CLIENT_ID",
        ),
    )
    mcp_epa_client_secret: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices(
            "MCP__EPA__CLIENT_SECRET",
            "MCP__EPA_CLIENT_SECRET",
            "MCP_EPA__CLIENT_SECRET",
            "MCP__CLIENT_SECRET",
        ),
    )
    # Максимум результатов одного MCP search.
    mcp_search_max_results: int = Field(
        default=5,
        ge=1,
        le=100,
        validation_alias=AliasChoices(
            "MCP__SEARCH_MAX_RESULTS",
            "MCP_SEARCH_MAX_RESULTS",
        ),
    )
    # Общий EPA passport (для vLLM и MCP), приоритет — MCP-специфичные имена.
    epa_base_url: str = Field(
        default="",
        validation_alias=AliasChoices(
            "MCP__EPA__BASE_URL",
            "MCP__EPA_BASE_URL",
            "MCP__BASE_URL",
            "EPA__BASE_URL",
        ),
    )
    epa_verify_ssl: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "MCP__EPA__VERIFY_SSL",
            "MCP__EPA_VERIFY_SSL",
            "EPA__VERIFY_SSL",
        ),
    )
    # Готовый токен для локальной отладки (не для prod).
    epa_debug_auth_header: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices(
            "MCP__EPA__DEBUG_AUTH_HEADER",
            "MCP__EPA_DEBUG_AUTH_HEADER",
            "EPA__DEBUG_AUTH_HEADER",
        ),
    )


def get_mcp_settings() -> McpSettings:
    """Возвращает настройки MCP, перечитывая окружение при каждом вызове."""
    return McpSettings()
