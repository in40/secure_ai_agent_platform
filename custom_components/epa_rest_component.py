"""EpaRestCall — вызов произвольного REST API с EPA-токеном (client_credentials).

Токен берётся через _vllm_tyk_lib.epa (кэш процесса, упреждающее обновление).
URL метода вписывается в поле компонента (или подаётся связкой от ноды).
"""

from __future__ import annotations

import json

import httpx
from _vllm_tyk_lib.epa import epa_bearer_headers, fetch_vllm_epa_access_token
from _vllm_tyk_lib.tyk_settings import get_vllm_tyk_settings
from langflow.custom import Component
from langflow.io import BoolInput, DropdownInput, IntInput, MessageTextInput, MultilineInput, Output
from langflow.logging.logger import logger
from langflow.schema.data import Data
from langflow.schema.message import Message


def _as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    t = getattr(value, "text", None)
    if isinstance(t, str):
        return t
    return str(value)


class EpaRestCallComponent(Component):
    display_name = "EPA REST Call"
    description = "REST-вызов с EPA Bearer-токеном (url в поле компонента или связкой)."
    icon = "send"
    name = "EpaRestCall"

    inputs = [
        MessageTextInput(
            name="url",
            display_name="URL",
            info="Полный URL эндпоинта (можно подавать связкой от ноды).",
        ),
        DropdownInput(
            name="method",
            display_name="Method",
            options=["GET", "POST", "PUT", "PATCH", "DELETE"],
            value="POST",
        ),
        MultilineInput(
            name="body",
            display_name="Body",
            info="Тело запроса: JSON-строка или текст (для GET игнорируется).",
        ),
        MultilineInput(
            name="extra_headers",
            display_name="Extra Headers (JSON)",
            info='Доп. заголовки JSON, напр. {"X-Correlation-Id":"1"}.',
            advanced=True,
        ),
        DropdownInput(
            name="auth_mode",
            display_name="Auth",
            options=["epa", "api_key", "none"],
            value="epa",
            info="epa — Bearer из EPA (VLLM_EPA_AUTH=true, EPA__* в env); api_key — VLLM_API_KEY.",
        ),
        IntInput(name="timeout", display_name="Timeout (s)", value=30, advanced=True),
        BoolInput(name="ssl_verify", display_name="Verify SSL", value=True, advanced=True),
    ]

    outputs = [
        Output(name="response", display_name="Response", method="build_response", types=["Data", "JSON", "Message", "Str", "Text"]),
        Output(name="text", display_name="Response Text", method="as_message", types=["Data", "JSON", "Message", "Str", "Text"]),
    ]

    async def as_message(self) -> Message:
        try:
            url = _as_text(self.url).strip()
            if not url.startswith(("http://", "https://")):
                msg = f"URL должен начинаться с http(s)://, получено: {url[:80]!r}"
                raise ValueError(msg)
            result = await self.build_response()
            return Message(text=json.dumps(result.data, ensure_ascii=False))
        except Exception as exc:  # noqa: BLE001
            return Message(
                text=f"EPA REST Call (демо-ошибка контракта): {type(exc).__name__}: {str(exc)[:200]}",
                error=True,
            )

    def _headers(self, token: str | None) -> dict[str, str]:
        headers: dict[str, str] = {}
        raw = _as_text(self.extra_headers).strip()
        if raw:
            try:
                headers.update({str(k): str(v) for k, v in json.loads(raw).items()})
            except json.JSONDecodeError as exc:
                msg = f"Extra Headers — не JSON: {exc}"
                raise ValueError(msg) from exc
        if self.auth_mode == "epa" and token:
            headers.update(epa_bearer_headers(token))
        elif self.auth_mode == "api_key":
            settings = get_vllm_tyk_settings()
            headers["Authorization"] = f"Bearer {settings.vllm_api_key.get_secret_value()}"
        return headers

    def _body_bytes(self) -> tuple[bytes | None, dict[str, str]]:
        if self.method == "GET":
            return None, {}
        raw = _as_text(self.body)
        if not raw.strip():
            return None, {}
        try:
            parsed = json.loads(raw)
            return json.dumps(parsed).encode("utf-8"), {"Content-Type": "application/json"}
        except json.JSONDecodeError:
            return raw.encode("utf-8"), {"Content-Type": "text/plain; charset=utf-8"}

    async def build_response(self) -> Data:
        url = _as_text(self.url).strip()
        if not url:
            msg = "EPA REST Call: не задан URL"
            raise ValueError(msg)
        token = None
        if self.auth_mode == "epa":
            settings = get_vllm_tyk_settings()
            token = await fetch_vllm_epa_access_token(settings)
        body, ctype = self._body_bytes()
        headers = self._headers(token)
        headers.update(ctype)
        logger.info("EpaRestCall: запрос", method=self.method, url=url[:200], auth=self.auth_mode)
        async with httpx.AsyncClient(timeout=int(self.timeout or 30), verify=self.ssl_verify) as client:
            resp = await client.request(self.method, url, content=body, headers=headers)
        text = resp.text
        try:
            parsed: object = json.loads(text)
        except json.JSONDecodeError:
            parsed = text
        result = Data(
            url=url,
            method=self.method,
            status_code=resp.status_code,
            ok=resp.is_success,
            body=parsed,
        )
        logger.info("EpaRestCall: ответ", method=self.method, url=url[:200], status=resp.status_code)
        self.status = result
        return result
