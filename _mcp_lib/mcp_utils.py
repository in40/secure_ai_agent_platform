"""Утилиты нормализации ответов и значений для MCP-компонентов."""

from __future__ import annotations

from typing import cast

_EMPTY_SEARCH_MARKERS = (
    "capturedstderr",
    "пустой список результатов",
    "поиск не вернул результатов",
    "search вернул пустой",
)


def resolve_message_text(value: object) -> str:
    """Извлекает строку из Message, Data или plain str."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()

    if hasattr(value, "text"):
        text = getattr(value, "text", None)
        if isinstance(text, str):
            return text.strip()
        return ""

    data = getattr(value, "data", None)
    if isinstance(data, dict):
        text_value = data.get("text")
        if isinstance(text_value, str) and text_value.strip():
            return text_value.strip()
        url = data.get("url")
        if isinstance(url, str):
            return url.strip()

    return str(value).strip()


def normalize_search_rows(payload: object) -> dict[str, object]:
    """Приводит ответ /api/search к виду, совместимому с Loop и Parser `{url}`."""
    if isinstance(payload, dict) and "error" in payload:
        return {"error": str(payload["error"])}

    items: list[object]
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict) and isinstance(payload.get("results"), list):
        items = cast("list[object]", payload["results"])
    elif isinstance(payload, dict):
        items = [payload]
    else:
        return {"error": f"Неожиданный формат ответа search: {type(payload).__name__}"}

    normalized: list[dict[str, object]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        row: dict[str, object] = dict(item)
        if not row.get("url") and isinstance(row.get("link"), str):
            row["url"] = row["link"]
        normalized.append(row)

    if not normalized:
        return {"error": "Search вернул пустой список результатов"}

    return {"results": normalized}


def normalize_fetch_payload(payload: object, url: str) -> dict[str, object]:
    """Приводит ответ /api/fetch к Data с полем text для TypeConverter → Message."""
    if isinstance(payload, dict):
        if "error" in payload:
            return {"error": str(payload["error"]), "url": url, "text": ""}
        data: dict[str, object] = dict(payload)
        content = data.get("content") or data.get("text") or data.get("markdown") or data.get("body")
        if isinstance(content, str) and content and not data.get("text"):
            data["text"] = content
        data.setdefault("url", url)
        if "text" not in data:
            data["text"] = ""
        return data

    if isinstance(payload, str):
        return {"text": payload, "url": url}

    return {"text": str(payload), "url": url}


def is_empty_mcp_search_reason(reason: str) -> bool:
    """Пустая выдача или битый ответ воркера MCP — не ошибка задачи @Ада."""
    text = reason.casefold()
    return any(marker in text for marker in _EMPTY_SEARCH_MARKERS)


def mcp_error_data(message: str) -> dict[str, object]:
    """Формирует полезную нагрузку Data с ошибкой и пустым text."""
    return {"error": message, "text": ""}
