"""EPA access token для MCP search/fetch через Tyk (client_credentials).

Использует общий EPA__BASE_URL и отдельный сервисный ТУЗ MCP
(MCP__EPA__CLIENT_ID / MCP__EPA__CLIENT_SECRET). Кэш токена — в памяти
процесса, синхронизация через ``threading.Lock`` (без привязки к event loop).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from urllib.parse import urljoin

import requests
from loguru import logger

from _mcp_lib.mcp_settings import McpSettings

_EPA_TOKEN_ENDPOINT_PATH = "passport/oauth2/token"
_EPA_GRANT_TYPE = "client_credentials"
_EPA_HEADERS = {"Content-Type": "application/x-www-form-urlencoded"}
_EPA_REQUEST_TIMEOUT_SECONDS = 10.0
_EPA_TOKEN_REFRESH_LAG_SECONDS = 10


@dataclass(frozen=True)
class _CachedToken:
    """Локально закэшированный EPA-токен процесса."""

    access_token: str
    expires_at: datetime
    signature: str

    def is_valid(self, signature: str) -> bool:
        """Проверяет, можно ли ещё использовать токен для этих настроек."""
        return self.signature == signature and datetime.now(UTC) < self.expires_at


_token_lock = Lock()
_cached_token: _CachedToken | None = None


def mask_sensitive_value(value: object | None) -> str:
    """Маскирует 80% середины значения, оставляя диагностические края."""
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""
    if len(text) <= 4:
        return "•" * len(text)
    masked_len = max(1, round(len(text) * 0.8))
    visible_len = len(text) - masked_len
    left_len = visible_len // 2
    right_len = visible_len - left_len
    return f"{text[:left_len]}{'•' * masked_len}{text[-right_len:]}"


def _secret_to_string(value: object | None) -> str:
    """Возвращает строковое значение SecretStr/строки."""
    if value is None:
        return ""
    get_secret_value = getattr(value, "get_secret_value", None)
    if callable(get_secret_value):
        return str(get_secret_value())
    return str(value)


def strip_bearer_prefix(token: str) -> str:
    """Удаляет префикс Bearer из токена."""
    stripped = token.strip()
    if stripped.lower().startswith("bearer "):
        return stripped[7:].strip()
    return stripped


def _token_endpoint(base_url: str) -> str:
    """Формирует endpoint получения EPA-токена по EPA__BASE_URL."""
    if not base_url.strip():
        msg = "MCP_EPA_AUTH=true: задайте EPA__BASE_URL"
        raise ValueError(msg)
    return urljoin(f"{base_url.strip().rstrip('/')}/", _EPA_TOKEN_ENDPOINT_PATH)


def _parse_token_response(payload: object) -> tuple[str, int]:
    """Извлекает access_token и expires_in из ответа EPA."""
    if not isinstance(payload, dict):
        msg = "EPA вернула не JSON-объект"
        raise ValueError(msg)
    access_token_raw = payload.get("access_token")
    expires_in_raw = payload.get("expires_in")
    if not isinstance(access_token_raw, str) or not access_token_raw.strip():
        msg = "EPA не вернула строковый access_token"
        raise ValueError(msg)
    if not isinstance(expires_in_raw, int) or expires_in_raw <= 0:
        msg = "EPA не вернула положительный expires_in"
        raise ValueError(msg)
    return strip_bearer_prefix(access_token_raw), expires_in_raw


def _resolve_epa_config(settings: McpSettings) -> tuple[str, str, str, bool, str]:
    """Возвращает (base_url, client_id, client_secret, verify_ssl, debug_header)."""
    base_url = settings.epa_base_url.strip()
    verify_ssl = settings.epa_verify_ssl
    debug_header = strip_bearer_prefix(_secret_to_string(settings.epa_debug_auth_header))
    if debug_header:
        return base_url, "", "", verify_ssl, debug_header
    client_id = settings.mcp_epa_client_id.strip()
    client_secret = _secret_to_string(settings.mcp_epa_client_secret).strip()
    if not base_url:
        msg = "MCP_EPA_AUTH=true: задайте EPA__BASE_URL"
        raise ValueError(msg)
    if not client_id or not client_secret:
        msg = (
            "MCP_EPA_AUTH=true: задайте MCP__EPA__CLIENT_ID (MCP_EPA__CLIENT_ID) "
            "и MCP__EPA__CLIENT_SECRET (MCP_EPA__CLIENT_SECRET) "
            "или EPA__DEBUG_AUTH_HEADER для локальной отладки"
        )
        raise ValueError(msg)
    return base_url, client_id, client_secret, verify_ssl, ""


def mcp_uses_epa_auth(settings: McpSettings) -> bool:
    """True, если MCP__API_BASE ходит через Tyk с EPA access_token."""
    return settings.mcp_epa_auth


def _request_new_token(
    *,
    base_url: str,
    client_id: str,
    client_secret: str,
    verify_ssl: bool,
) -> tuple[str, int]:
    """Запрашивает новый токен в EPA (client_credentials)."""
    token_url = _token_endpoint(base_url)
    response = requests.post(
        token_url,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": _EPA_GRANT_TYPE,
        },
        headers=_EPA_HEADERS,
        timeout=_EPA_REQUEST_TIMEOUT_SECONDS,
        verify=verify_ssl,
    )
    response.raise_for_status()
    return _parse_token_response(response.json())


def fetch_mcp_epa_access_token_sync(settings: McpSettings) -> str:
    """Синхронно возвращает EPA access_token для MCP (кэш в памяти процесса)."""
    base_url, client_id, client_secret, verify_ssl, debug_header = _resolve_epa_config(settings)
    if debug_header:
        logger.debug(
            "MCP EPA: токен взят из EPA__DEBUG_AUTH_HEADER",
            authorization=f"Bearer {mask_sensitive_value(debug_header)}",
        )
        return debug_header

    global _cached_token  # noqa: PLW0603
    secret_hash = hashlib.sha256(client_secret.encode("utf-8")).hexdigest()
    signature = f"{base_url}|{client_id}|{secret_hash}"
    with _token_lock:
        cached = _cached_token
        if cached is not None and cached.is_valid(signature):
            logger.debug(
                "MCP EPA: токен взят из локального кэша",
                authorization=f"Bearer {mask_sensitive_value(cached.access_token)}",
                expires_at=cached.expires_at.isoformat(),
            )
            return cached.access_token
        access_token, expires_in = _request_new_token(
            base_url=base_url,
            client_id=client_id,
            client_secret=client_secret,
            verify_ssl=verify_ssl,
        )
        ttl_seconds = max(expires_in - _EPA_TOKEN_REFRESH_LAG_SECONDS, 0)
        _cached_token = _CachedToken(
            access_token=access_token,
            expires_at=datetime.now(UTC) + timedelta(seconds=ttl_seconds),
            signature=signature,
        )
    logger.info(
        "MCP EPA: получен access_token",
        authorization=f"Bearer {mask_sensitive_value(access_token)}",
        expires_in=expires_in,
        client_id=mask_sensitive_value(client_id),
    )
    return access_token


def mcp_epa_request_headers(settings: McpSettings, access_token: str | None = None) -> dict[str, str]:
    """Authorization для MCP через Tyk."""
    token = access_token or fetch_mcp_epa_access_token_sync(settings)
    return {"Authorization": f"Bearer {strip_bearer_prefix(token)}"}
