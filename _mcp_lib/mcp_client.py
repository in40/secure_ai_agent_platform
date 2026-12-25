"""HTTP-клиент удалённого MCP API (search / fetch) для компонентов langflow."""

from __future__ import annotations

from time import perf_counter
from typing import cast

import requests
from loguru import logger

from _mcp_lib.mcp_epa import (
    mcp_epa_request_headers,
    mcp_uses_epa_auth,
    mask_sensitive_value,
)
from _mcp_lib.mcp_settings import McpSettings
from _mcp_lib.mcp_utils import normalize_fetch_payload, normalize_search_rows


def mcp_request_headers(settings: McpSettings) -> dict[str, str]:
    """Формирует заголовки запроса к удалённому MCP API."""
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if mcp_uses_epa_auth(settings):
        headers.update(mcp_epa_request_headers(settings))
        return headers
    api_key = settings.mcp_api_key.get_secret_value()
    if api_key:
        headers["X-API-Key"] = api_key
    return headers


def _auth_log_fields(headers: dict[str, str], settings: McpSettings) -> dict[str, object]:
    """Безопасные поля авторизации для логов (секреты маскируются)."""
    if mcp_uses_epa_auth(settings):
        return {
            "auth_mode": "epa",
            "authorization": mask_sensitive_value(headers.get("Authorization")),
        }
    return {
        "auth_mode": "api_key",
        "mcp_api_key": mask_sensitive_value(headers.get("X-API-Key")),
    }


def _resolve_mcp_endpoint(settings: McpSettings, path: str) -> str:
    """Собирает полный URL MCP-метода из MCP__API_BASE и пути из env."""
    base = settings.mcp_api_base.rstrip("/")
    normalized_path = path if path.startswith("/") else f"/{path}"
    return f"{base}{normalized_path}"


def _provider_error(resp: requests.Response) -> str:
    """Достаёт текст ошибки провайдера из тела ответа 502."""
    try:
        body = resp.json() if resp.content else {}
    except ValueError:
        return "unknown"
    if isinstance(body, dict):
        return str(body.get("error", "unknown"))
    return "unknown"


def remote_mcp_search(
    settings: McpSettings,
    query: str,
    *,
    count: int = 5,
    timeout: float | None = None,
) -> tuple[list[dict[str, object]], str | None]:
    """Выполняет POST /api/search и возвращает (results, error)."""
    base = settings.mcp_api_base.rstrip("/")
    if not base:
        return [], "MCP_API_BASE не задан"

    resolved_timeout = timeout if timeout is not None else settings.mcp_search_timeout_seconds
    endpoint = _resolve_mcp_endpoint(settings, settings.mcp_search_path)
    started_at = perf_counter()
    try:
        headers = mcp_request_headers(settings)
        logger.debug(
            "MCP search: HTTP POST",
            endpoint=endpoint,
            query=query,
            count=count,
            header_names=list(headers),
            **_auth_log_fields(headers, settings),
        )
        resp = requests.post(
            endpoint,
            json={"query": query, "count": count},
            headers=headers,
            timeout=resolved_timeout,
            verify=settings.mcp_ssl_verify,
        )
        if resp.status_code == 502:
            error = f"Search provider timed out: {_provider_error(resp)}"
            logger.warning(
                "MCP search: таймаут провайдера",
                endpoint=endpoint,
                query=query,
                error=error,
                duration_ms=round((perf_counter() - started_at) * 1000),
            )
            return [], error
        if resp.status_code == 401:
            logger.warning(
                "MCP search: 401 Unauthorized",
                endpoint=endpoint,
                query=query,
                **_auth_log_fields(headers, settings),
            )
        resp.raise_for_status()
        normalized = normalize_search_rows(resp.json())
        if "error" in normalized:
            error_text = str(normalized["error"])
            logger.warning(
                "MCP search вернул ошибку",
                query=query,
                error=error_text,
                duration_ms=round((perf_counter() - started_at) * 1000),
            )
            return [], error_text
        results = normalized.get("results", [])
        if not isinstance(results, list):
            return [], "Search вернул некорректный список результатов"
        typed_results = cast("list[dict[str, object]]", results)
        duration_ms = round((perf_counter() - started_at) * 1000)
        logger.info(
            "MCP search выполнен",
            endpoint=endpoint,
            query=query,
            result_count=len(typed_results),
            duration_ms=duration_ms,
        )
        return typed_results, None
    except requests.exceptions.Timeout:
        logger.error(
            "MCP search: таймаут",
            endpoint=endpoint,
            query=query,
            timeout_seconds=resolved_timeout,
            duration_ms=round((perf_counter() - started_at) * 1000),
        )
        return [], f"Search request timed out after {int(resolved_timeout)}s"
    except Exception as exc:  # noqa: BLE001
        logger.exception(
            "MCP search: ошибка запроса",
            endpoint=endpoint,
            query=query,
            duration_ms=round((perf_counter() - started_at) * 1000),
        )
        return [], f"Search failed: {exc!s}"


def remote_mcp_fetch(
    settings: McpSettings,
    url: str,
    *,
    timeout: float | None = None,
) -> tuple[dict[str, object], str | None]:
    """Выполняет POST /api/fetch и возвращает (payload, error)."""
    base = settings.mcp_api_base.rstrip("/")
    if not base:
        return {"text": "", "url": url}, "MCP_API_BASE не задан"

    resolved_timeout = timeout if timeout is not None else settings.mcp_fetch_timeout_seconds
    endpoint = _resolve_mcp_endpoint(settings, settings.mcp_fetch_path)
    started_at = perf_counter()
    try:
        headers = mcp_request_headers(settings)
        logger.debug(
            "MCP fetch: HTTP POST",
            endpoint=endpoint,
            url=url,
            header_names=list(headers),
            **_auth_log_fields(headers, settings),
        )
        resp = requests.post(
            endpoint,
            json={"url": url},
            headers=headers,
            timeout=resolved_timeout,
            verify=settings.mcp_ssl_verify,
        )
        logger.debug(
            "MCP fetch: ответ HTTP",
            url=url,
            http_status=resp.status_code,
            duration_ms=round((perf_counter() - started_at) * 1000),
        )
        if resp.status_code == 502:
            error = f"Fetch provider timed out: {_provider_error(resp)}"
            logger.warning(
                "MCP fetch: таймаут провайдера",
                url=url,
                error=error,
                duration_ms=round((perf_counter() - started_at) * 1000),
            )
            return {"text": "", "url": url}, error
        if resp.status_code == 401:
            logger.warning(
                "MCP fetch: 401 Unauthorized",
                endpoint=endpoint,
                url=url,
                **_auth_log_fields(headers, settings),
            )
        resp.raise_for_status()
        data = normalize_fetch_payload(resp.json(), url)
        if data.get("error"):
            error_text = str(data["error"])
            logger.warning(
                "MCP fetch: ошибка в ответе",
                url=url,
                error=error_text,
                duration_ms=round((perf_counter() - started_at) * 1000),
            )
            return data, error_text
        text_len = len(str(data.get("text", "")))
        duration_ms = round((perf_counter() - started_at) * 1000)
        logger.info(
            "MCP fetch выполнен",
            endpoint=endpoint,
            url=url,
            text_length=text_len,
            duration_ms=duration_ms,
        )
        return data, None
    except requests.exceptions.Timeout:
        logger.error(
            "MCP fetch: таймаут",
            endpoint=endpoint,
            url=url,
            timeout_seconds=resolved_timeout,
            duration_ms=round((perf_counter() - started_at) * 1000),
        )
        return {"text": "", "url": url}, f"Fetch request timed out after {int(resolved_timeout)}s"
    except Exception as exc:  # noqa: BLE001
        logger.exception(
            "MCP fetch: ошибка запроса",
            endpoint=endpoint,
            url=url,
            duration_ms=round((perf_counter() - started_at) * 1000),
        )
        return {"text": "", "url": url}, f"Fetch failed: {exc!s}"
