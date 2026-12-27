"""FrontendToolsLLM — LLM с клиентскими инструментами: tool-вызовы возвращаются приказом, не исполняются.

Паттерн client-owned tools (OpenAI Agents SDK): сервер знает только схемы инструментов,
фронт исполняет их своим user-токеном и присылает результат следующим запросом.
История диалога — на клиенте (stateless сервер).

Формат input_value (JSON-строка):
{
  "messages": [ {"role":"user","content":"..."}, ... ],   # OpenAI-формат, история на клиенте
  "tools":    [ {"type":"function","function":{"name":...,"description":...,"parameters":{...}}} ],
  "tool_results": [ {"call_id":"...","name":"...","arguments":"{...}","output":"..."} ]  # альтернатива messages-расширению
}
Либо простой текст — тогда это один user-запрос без инструментов.

Ответ:
- текст модели — как обычно;
- если модель вызвала инструмент — JSON-приказ:
  {"type":"tool_call","calls":[{"call_id","name","arguments"}]}
  клиент исполняет каждый, добавляет tool_results и повторяет запрос.
"""

from __future__ import annotations

import json

from _vllm_tyk_lib import vllm_call
from _vllm_tyk_lib.tyk_settings import get_vllm_tyk_settings
from langflow.custom import Component
from langflow.field_typing.range_spec import RangeSpec
from langflow.io import DropdownInput, IntInput, MessageInput, MultilineInput, Output, SliderInput
from langflow.logging.logger import logger
from langflow.schema.message import Message

MODEL_CHOICES = ["qwen3.5-27b-q8-mtp-vision"]

import os as _os  # noqa: E402

_extra = [x.strip() for x in _os.environ.get("VLLM_MODEL_CHOICES", "").split(",") if x.strip()]
for _m in _extra:
    if _m not in MODEL_CHOICES:
        MODEL_CHOICES.append(_m)


def _extract_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    t = getattr(value, "text", None)
    return t if isinstance(t, str) else str(value)


def _parse_payload(raw: str) -> tuple[list[dict], list[dict]]:
    """input_value -> (messages, tools). Текст = один user-запрос; JSON = полный контракт."""
    raw = raw.strip()
    if not raw.startswith("{"):
        return [{"role": "user", "content": raw}], []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return [{"role": "user", "content": raw}], []
    if not isinstance(data, dict):
        return [{"role": "user", "content": raw}], []
    tools = data.get("tools") if isinstance(data.get("tools"), list) else []
    messages = data.get("messages") if isinstance(data.get("messages"), list) else []
    messages = [m for m in messages if isinstance(m, dict) and m.get("role")]
    if not messages and isinstance(data.get("q"), str) and data["q"].strip():
        messages = [{"role": "user", "content": data["q"].strip()}]
    for tr in data.get("tool_results") or []:
        if not isinstance(tr, dict):
            continue
        call_id = str(tr.get("call_id") or "")
        messages.append({
            "role": "assistant",
            "content": None,
            "tool_calls": [{
                "id": call_id,
                "type": "function",
                "function": {"name": str(tr.get("name") or ""), "arguments": str(tr.get("arguments") or "{}")},
            }],
        })
        out = tr.get("output")
        messages.append({
            "role": "tool",
            "tool_call_id": call_id,
            "content": out if isinstance(out, str) else json.dumps(out, ensure_ascii=False),
        })
    if not messages:
        msg = "FrontendToolsLLM: в payload нет messages/q"
        raise ValueError(msg)
    return messages, tools


class FrontendToolsLLMComponent(Component):
    display_name = "Frontend Tools LLM"
    description = "vLLM с tools из запроса; tool-вызовы возвращаются приказом на фронт (история на клиенте)."
    icon = "wrench"
    name = "FrontendToolsLLM"

    inputs = [
        DropdownInput(
            name="model_name",
            display_name="Model",
            options=MODEL_CHOICES,
            value=MODEL_CHOICES[0],
            info="Модель шлюза (должна поддерживать tool-calling).",
        ),
        MessageInput(
            name="input_value",
            display_name="Request (текст или JSON)",
            info='JSON: {"messages":[...], "tools":[...]} или tool_results; либо простой текст.',
        ),
        MultilineInput(name="system_message", display_name="System Message", info="Системное сообщение."),
        SliderInput(
            name="temperature",
            display_name="Temperature",
            value=0.1,
            range_spec=RangeSpec(min=0, max=2, step=0.01),
            advanced=True,
        ),
        IntInput(name="max_tokens", display_name="Max tokens", value=4000, advanced=True),
    ]

    outputs = [
        Output(name="text_output", display_name="Answer / Tool Call", method="text_response", types=["Data", "JSON", "Message", "Str", "Text"]),
    ]

    async def text_response(self) -> Message:
        try:
                settings = get_vllm_tyk_settings()
                model_name = str(self.model_name or MODEL_CHOICES[0]).strip()
                messages, tools = _parse_payload(_extract_text(self.input_value))
                system_text = _extract_text(self.system_message).strip()
                logger.info(
                    "FrontendToolsLLM: запрос",
                    model=model_name,
                    messages=len(messages),
                    tools=len(tools),
                    system_chars=len(system_text),
                )
                request = vllm_call.VllmTykChatRequest(
                    model_name=model_name,
                    system_message=system_text,
                    messages=tuple(messages),
                    tools=tuple(tools),
                    max_tokens=int(self.max_tokens or 4000),
                    temperature=float(self.temperature) if self.temperature is not None else 0.1,
                    enable_thinking=False,
                )
                message = await vllm_call.ainvoke_vllm_chat_message(settings, request)
                tool_calls = message.get("tool_calls") or []
                if tool_calls:
                    calls = []
                    for tc in tool_calls:
                        fn = tc.get("function") or {}
                        args_raw = fn.get("arguments") or "{}"
                        try:
                            args: object = json.loads(args_raw)
                        except json.JSONDecodeError:
                            args = args_raw
                        calls.append({"call_id": tc.get("id") or "", "name": fn.get("name") or "", "arguments": args})
                    out = Message(text=json.dumps({"type": "tool_call", "calls": calls}, ensure_ascii=False))
                    logger.info("FrontendToolsLLM: tool-вызов наружу", calls=[c["name"] for c in calls])
                else:
                    text = message.get("content") or message.get("reasoning") or ""
                    text = vllm_call.strip_llm_thinking(str(text)).strip()
                    out = Message(text=text)
                    logger.info("FrontendToolsLLM: текстовый ответ", chars=len(text))
                self.status = out
                return out
        except Exception as exc:  # noqa: BLE001
            return Message(
                text=f"Frontend Tools LLM (демо-ошибка контракта): {type(exc).__name__}: {str(exc)[:200]}"
                "\nДля этого компонента нужен клиент, объявляющий tools в запросе (mobile-контракт).",
                error=True,
            )
