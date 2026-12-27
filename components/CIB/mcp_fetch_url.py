"""Компонент загрузки URL через удалённый MCP-сервер (langflow backend + UI)."""

from __future__ import annotations

from _mcp_lib.component_log import (
    component_node_id,
    log_component_debug,
    log_component_info,
    log_component_warning,
)
from _mcp_lib.mcp_client import remote_mcp_fetch
from _mcp_lib.mcp_settings import get_mcp_settings
from _mcp_lib.mcp_utils import mcp_error_data, resolve_message_text
from langflow.custom import Component
from langflow.io import IntInput, MessageTextInput, Output
from langflow.schema.data import Data


def _error_data(message: str) -> Data:
    """Оборачивает ошибку MCP в Data для downstream-конвертеров."""
    return Data(data=mcp_error_data(message))


class MCPFetchURL(Component):
    """Загружает содержимое веб-страницы через MCP HTTP API."""

    display_name = "MCP Fetch URL"
    description = "Fetch a web page via MCP server"
    icon = "globe"
    name = "MCPFetchURL"

    inputs = [
        MessageTextInput(name="url", display_name="URL to Fetch", tool_mode=True),
        IntInput(
            name="max_content_chars",
            display_name="Max Content Chars",
            value=0,
            advanced=True,
            info="0 = без обрезки; для @Ада per-page LLM рекомендуется 4000 (parity с AdaWebResearch)",
        ),
    ]
    outputs = [
        Output(name="content", display_name="Content", method="fetch", types=["Message", "Data", "Str", "Text", "JSON"]),
    ]

    def fetch(self) -> Data:
        """Загружает страницу через MCP и возвращает Data с полем text."""
        settings = get_mcp_settings()
        raw_url = self.url
        url = resolve_message_text(raw_url)
        node_id = component_node_id(self)

        log_component_debug(
            "MCPFetchURL: старт fetch",
            component=self.name,
            node_id=node_id,
            url=url,
            raw_type=type(raw_url).__name__,
        )

        if not url:
            log_component_warning(
                "MCPFetchURL: пропуск — пустой URL",
                component=self.name,
                node_id=node_id,
                raw_type=type(raw_url).__name__,
            )
            return _error_data("URL to fetch is empty")

        if not url.startswith(("http://", "https://")):
            log_component_warning(
                "MCPFetchURL: пропуск — некорректный URL",
                component=self.name,
                node_id=node_id,
                url=url,
            )
            return _error_data(f"Invalid URL (expected http/https): {url}")

        log_component_info(
            "MCPFetchURL: начало fetch",
            component=self.name,
            node_id=node_id,
            url=url,
        )
        data, error = remote_mcp_fetch(settings, url)
        if error:
            log_component_warning(
                "MCPFetchURL: fetch не выполнен",
                component=self.name,
                node_id=node_id,
                url=url,
                reason=error,
            )
            return _error_data(error)

        text_len = len(str(data.get("text", ""))) if isinstance(data, dict) else 0
        log_component_info(
            "MCPFetchURL: fetch выполнен",
            component=self.name,
            node_id=node_id,
            url=url,
            text_length=text_len,
        )

        max_chars = int(self.max_content_chars) if self.max_content_chars else 0
        if max_chars > 0 and isinstance(data, dict):
            text = data.get("text")
            if isinstance(text, str) and len(text) > max_chars:
                data = dict(data)
                data["text"] = text[:max_chars] + "\n…"
                log_component_warning(
                    "MCPFetchURL: контент обрезан",
                    component=self.name,
                    node_id=node_id,
                    url=url,
                    max_chars=max_chars,
                    original_chars=len(text),
                )
        return Data(data=data)
