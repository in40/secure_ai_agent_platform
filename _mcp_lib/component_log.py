"""Логирование и прерывание выполнения для MCP-компонентов."""

from __future__ import annotations

from typing import NoReturn

from loguru import logger


def component_node_id(component: object, *, default: str = "unknown") -> str:
    """Возвращает id узла графа или имя класса компонента."""
    node_id = getattr(component, "_id", None)
    if node_id:
        return str(node_id)
    name = getattr(component, "name", None)
    if isinstance(name, str) and name:
        return name
    return default


def log_component_debug(
    message: str,
    *,
    component: str,
    node_id: str,
    **fields: object,
) -> None:
    """DEBUG: детали выполнения (видны при LANGFLOW_LOG_LEVEL=DEBUG)."""
    logger.debug(message, component=component, node_id=node_id, **fields)


def log_component_info(
    message: str,
    *,
    component: str,
    node_id: str,
    **fields: object,
) -> None:
    """INFO: ключевой этап компонента."""
    logger.info(message, component=component, node_id=node_id, **fields)


def log_component_warning(
    message: str,
    *,
    component: str,
    node_id: str,
    **fields: object,
) -> None:
    """WARNING: восстановимая аномалия, выполнение продолжается."""
    logger.warning(message, component=component, node_id=node_id, **fields)


def log_component_error(
    message: str,
    *,
    component: str,
    node_id: str,
    **fields: object,
) -> None:
    """ERROR: ошибка компонента."""
    logger.error(message, component=component, node_id=node_id, **fields)


def abort_mcp_component_failure(
    *,
    component: str,
    node_id: str,
    operation: str,
    reason: str,
    query: str = "",
    url: str = "",
    endpoint: str = "",
) -> NoReturn:
    """Прерывает flow при ошибке MCP и пишет операторский лог."""
    fields: dict[str, object] = {"operation": operation, "reason": reason}
    if query:
        fields["query"] = query
    if url:
        fields["url"] = url
    if endpoint:
        fields["endpoint"] = endpoint
    logger.error("MCP {operation} не выполнен", component=component, node_id=node_id, **fields)
    raise ValueError(f"MCP {operation} не выполнен: {reason}")
