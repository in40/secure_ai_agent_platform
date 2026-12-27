"""Компонент веб-поиска через удалённый MCP-сервер (langflow backend + UI)."""

from __future__ import annotations

from _mcp_lib.component_log import (
    abort_mcp_component_failure,
    component_node_id,
    log_component_debug,
    log_component_info,
    log_component_warning,
)
from _mcp_lib.mcp_client import remote_mcp_search
from _mcp_lib.mcp_settings import McpSettings, get_mcp_settings
from _mcp_lib.mcp_utils import is_empty_mcp_search_reason, resolve_message_text
from langflow.custom import Component
from langflow.io import MessageTextInput, Output
from langflow.schema.data import Data


class MCPInternetSearch(Component):
    """Выполняет поиск в интернете через MCP HTTP API."""

    display_name = "MCP Internet Search"
    description = "Search the web via MCP server"
    icon = "search"
    name = "MCPInternetSearch"

    inputs = [
        MessageTextInput(name="query", display_name="Search Query", tool_mode=True),
    ]
    outputs = [
        Output(name="results", display_name="Results", method="search", types=["Message", "Data", "Str", "Text", "JSON"]),
    ]

    def _search_endpoint(self, settings: McpSettings) -> str:
        base = settings.mcp_api_base.rstrip("/")
        path = settings.mcp_search_path
        normalized_path = path if path.startswith("/") else f"/{path}"
        return f"{base}{normalized_path}"

    def _empty_results(self, *, node_id: str, query: str, endpoint: str, reason: str) -> Data:
        """Пустая выдача: Loop пропускается, финал @Ада отвечает из своих знаний."""
        log_component_warning(
            "MCPInternetSearch: поиск без результатов, flow продолжается",
            component=self.name,
            node_id=node_id,
            reason=reason,
            query=query,
            endpoint=endpoint,
        )
        return Data(data={"results": []})

    def search(self) -> Data:
        """Выполняет поиск через MCP и возвращает Data с полем results."""
        settings = get_mcp_settings()
        node_id = component_node_id(self)
        query = resolve_message_text(self.query)
        endpoint = self._search_endpoint(settings) if settings.mcp_api_base.strip() else ""

        log_component_debug(
            "MCPInternetSearch: старт search",
            component=self.name,
            node_id=node_id,
            query=query,
            endpoint=endpoint,
        )

        if not query:
            abort_mcp_component_failure(
                component=self.name,
                node_id=node_id,
                operation="search",
                reason="пустой поисковый запрос",
                endpoint=endpoint,
            )

        count = int(settings.mcp_search_max_results)
        results, error = remote_mcp_search(settings, query, count=count)
        if error and is_empty_mcp_search_reason(error):
            return self._empty_results(node_id=node_id, query=query, endpoint=endpoint, reason=error)
        if error:
            abort_mcp_component_failure(
                component=self.name,
                node_id=node_id,
                operation="search",
                reason=error,
                query=query,
                endpoint=endpoint,
            )
        if not results:
            return self._empty_results(
                node_id=node_id,
                query=query,
                endpoint=endpoint,
                reason="поиск не вернул результатов",
            )

        for row in results:
            row["query"] = query
        urls = [str(row.get("url", "")) for row in results if isinstance(row.get("url"), str)]
        log_component_info(
            "MCPInternetSearch: search выполнен",
            component=self.name,
            node_id=node_id,
            query=query,
            result_count=len(results),
            url_count=len(urls),
            endpoint=endpoint,
        )
        log_component_debug(
            "MCPInternetSearch: sample URLs",
            component=self.name,
            node_id=node_id,
            sample_urls=urls[:3],
        )
        return Data(data={"results": results})
