"""TykVLLMModel — vLLM через Tyk/EPA с захардкоженным списком из 2 моделей.

Наследует всю обвязку _vllm_tyk_lib (EPA-токен, RPS-лимит, retry, sync/async контур).
Модели выбираются из статического dropdown MODEL_CHOICES — список /models не запрашивается.
"""

from __future__ import annotations

import base64

from _vllm_tyk_lib import vllm_call
from _vllm_tyk_lib.epa import (
    chat_openai_epa_kwargs,
    fetch_vllm_epa_access_token_sync,
    vllm_uses_epa_auth,
)
from _vllm_tyk_lib.rate_limit import create_rate_limit_http_async_client, create_rate_limit_http_client
from _vllm_tyk_lib.tyk_settings import get_vllm_tyk_settings
from langchain_openai import ChatOpenAI
from langflow.base.models import LCModelComponent
from langflow.field_typing import LanguageModel
from langflow.field_typing.range_spec import RangeSpec
from langflow.io import DropdownInput, HandleInput, IntInput, MessageInput, MultilineInput, SliderInput
from langflow.logging.logger import logger
from langflow.schema.message import Message

# --- мост loguru(либа Tyk/EPA) -> langflow-логи (structlog, docker logs, OTel) ---
def _bridge_loguru() -> None:
    try:
        from loguru import logger as _loguru
    except ImportError:
        return
    if getattr(_bridge_loguru, "_done", False):
        return

    def _sink(message) -> None:
        rec = message.record
        line = rec["message"]
        if rec["extra"]:
            line += f" {dict(rec['extra'])}"
        try:
            logger.info(f"tyk-lib: {line}", level=rec["level"].name, where=rec["name"])
        except Exception:  # noqa: BLE001
            pass

    _loguru.add(_sink, level="INFO")
    _bridge_loguru._done = True


_bridge_loguru()

# ==== ЗАХАРКОЖЕННЫЕ МОДЕЛИ (id как в vLLM /models) ====
# Второй модели пока нет — можно добавить без пересборки:
#   VLLM_MODEL_CHOICES="qwen3.5-27b-q8-mtp-vision,вторая-модель"
MODEL_CHOICES = [
    "qwen3.5-27b-q8-mtp-vision",
]

import os as _os  # noqa: E402

_extra = [x.strip() for x in _os.environ.get("VLLM_MODEL_CHOICES", "").split(",") if x.strip()]
for _m in _extra:
    if _m not in MODEL_CHOICES:
        MODEL_CHOICES.append(_m)


def _model_needs_no_think(model_name: str) -> bool:
    return "Qwen3" in model_name


def _extract_text(value) -> str:
    """Достаёт текст из Message/list/dict/str.

    В этой версии lfx str(Message) возвращает JSON всего объекта
    (text, files, flow_id, state...), поэтому str() здесь недопустим.
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, Message):
        return value.text or ""
    if isinstance(value, dict):
        t = value.get("text")
        return t if isinstance(t, str) else str(value)
    if isinstance(value, (list, tuple)):
        return "\n".join(p for p in (_extract_text(v) for v in value) if p)
    t = getattr(value, "text", None)
    return t if isinstance(t, str) else str(value)


# ==== vision: извлечение картинок из Message/File/path -> base64 data-URL ====
_IMG_EXT_MIME = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp",
}
_MAX_IMAGE_BYTES = 15 * 1024 * 1024


def _file_path_of(item) -> str:
    """Путь к файлу из str / dict / File-объекта (Image, Data)."""
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for k in ("path", "file_path", "full_path"):
            if item.get(k):
                return str(item[k])
        return ""
    for attr in ("path", "file_path", "full_path"):
        v = getattr(item, attr, None)
        if v:
            return str(v)
    return ""


def _resolve_storage_path(path: str) -> str:
    """Относительный путь из v2 Files -> реальный путь в storage."""
    import os as _o
    if _o.path.isabs(path) and _o.path.exists(path):
        return path
    try:
        from lfx.services.deps import get_storage_service
        full = get_storage_service().get_full_path(path.lstrip("/"))
        if full and _o.path.exists(full):
            return str(full)
    except Exception:  # noqa: BLE001
        pass
    for base in ("/app/langflow", "/app/data/.langflow/storage", "/app/data/storage"):
        p = _o.path.join(base, path.lstrip("/"))
        if _o.path.exists(p):
            return p
    return path


def _image_data_urls(*values) -> tuple[str, ...]:
    """Собирает data-URL'ы картинок из Message (files), File, str-пути или списков."""
    out: list[str] = []
    queue: list[object] = list(values)
    while queue:
        v = queue.pop(0)
        if v is None or v == "":
            continue
        if isinstance(v, (list, tuple)):
            queue.extend(v)
            continue
        files = getattr(v, "files", None)
        if files:
            queue.extend(files if isinstance(files, (list, tuple)) else [files])
            continue
        path = _file_path_of(v)
        if not path:
            continue
        try:
            import os as _o
            path = _resolve_storage_path(path)
            if not _o.path.isfile(path):
                logger.warning("TykVLLMModel: картинка не найдена", path=path[:200])
                continue
            size = _o.path.getsize(path)
            if size <= 0 or size > _MAX_IMAGE_BYTES:
                continue
            mime = _IMG_EXT_MIME.get(_o.path.splitext(path)[1].lower())
            if mime is None:
                continue
            with open(path, "rb") as fh:
                b64 = base64.b64encode(fh.read()).decode()
            out.append(f"data:{mime};base64,{b64}")
        except Exception as exc:  # noqa: BLE001
            logger.warning("TykVLLMModel: картинка пропущена", path=path[:200], error=str(exc)[:200])
    return tuple(out)


class TykVLLMModelComponent(LCModelComponent):
    display_name = "TYK vLLM Model"
    description = "vLLM через Tyk/EPA; модель выбирается из двух захардкоженных."
    icon = "brain-circuit"
    name = "TykVLLMModel"

    inputs = [
        DropdownInput(
            name="model_name",
            display_name="Model",
            options=MODEL_CHOICES,
            value=MODEL_CHOICES[0],
            advanced=False,
            info="Одна из двух моделей шлюза.",
        ),
        MessageInput(name="input_value", display_name="Input", info="Текст, передаваемый модели."),
        HandleInput(
            name="image_input",
            display_name="Image (vision)",
            input_types=["Message", "File", "Data"],
            info="Картинка: Message с files (ChatInput + вложение) или путь к файлу. Отправляется vision-модели.",
        ),
        MultilineInput(
            name="system_message",
            display_name="System Message",
            info="Системное сообщение.",
            advanced=False,
        ),
        DropdownInput(
            name="reasoning_mode",
            display_name="Reasoning",
            options=["off", "on"],
            value="off",
            info=(
                "Thinking-режим Qwen3.8 (по умолчанию модель думает). off — chat_template_kwargs."
                "enable_thinking=false (+ /no_think в промпте), on — enable_thinking=true. "
                "Для off рекоменд. temperature=0.7, top_p=0.8, presence_penalty=1.5."
            ),
            advanced=False,
        ),
        SliderInput(
            name="temperature",
            display_name="Temperature",
            value=0.1,
            range_spec=RangeSpec(min=0, max=2, step=0.01),
            advanced=True,
        ),
        IntInput(name="max_tokens", display_name="Max tokens", value=4000, advanced=True),
    ]

    async def text_response(self) -> Message:
        settings = get_vllm_tyk_settings()
        model_name = str(self.model_name or MODEL_CHOICES[0]).strip()
        reasoning_on = str(getattr(self, "reasoning_mode", "off") or "off") == "on"
        input_text = _extract_text(self.input_value).strip()
        # API-контракт: "SYS:<системный промпт>\n<вопрос>" — маркер переопределяет поле System Message
        system_text = _extract_text(self.system_message).strip()
        if input_text.startswith("SYS:"):
            head, sep, tail = input_text[4:].partition("\n")
            system_text = head.strip() or system_text
            input_text = (tail if sep else "").strip()
        if not reasoning_on:
            input_text = vllm_call.apply_no_think_prompt(input_text)
        # картинки: из явного сокета image_input и (авто) из files у input_value
        image_urls = _image_data_urls(self.image_input, self.input_value)
        # API-контракт: маркер "IMG:<путь>" в тексте (run-API не инжектит files[] в ChatInput)
        import re as _re
        _tokens = _re.findall(r"IMG:(\S+)", input_text)
        if _tokens:
            input_text = _re.sub(r"IMG:\S+", "", input_text).strip()
            image_urls = image_urls + _image_data_urls(*_tokens)
        logger.info(
            "TykVLLMModel: запрос",
            model=model_name,
            api_base=str(getattr(settings, "vllm_api_base", "")),
            auth_mode="epa" if vllm_uses_epa_auth(settings) else "api_key",
            input_chars=len(input_text),
            system_chars=len(system_text),
            images=len(image_urls),
            max_tokens=int(self.max_tokens or 4000),
        )
        import time as _time

        _t0 = _time.monotonic()
        try:
            cleaned = await vllm_call.ainvoke_vllm_chat_http(
                settings,
                vllm_call.VllmTykChatRequest(
                    user_message=input_text,
                    system_message=system_text,
                    model_name=model_name,
                    max_tokens=int(self.max_tokens or 4000),
                    temperature=self.temperature if self.temperature is not None else 0.1,
                    enable_thinking=reasoning_on,
                    image_urls=image_urls,
                ),
            )
        except Exception as exc:
            logger.error(
                "TykVLLMModel: ошибка запроса",
                model=model_name,
                error_type=type(exc).__name__,
                error=str(exc)[:500],
                secs=round(_time.monotonic() - _t0, 1),
            )
            raise
        result = Message(text=cleaned)
        logger.info(
            "TykVLLMModel: ответ получен",
            model=model_name,
            output_chars=len(cleaned),
            secs=round(_time.monotonic() - _t0, 1),
        )
        self.status = result
        return result

    def build_model(self) -> LanguageModel:
        settings = get_vllm_tyk_settings()
        model_name = str(self.model_name or MODEL_CHOICES[0]).strip()
        logger.info(
            "TykVLLMModel: сборка ChatOpenAI",
            model=model_name,
            api_base=str(getattr(settings, "vllm_api_base", "")),
            auth_mode="epa" if vllm_uses_epa_auth(settings) else "api_key",
        )
        kwargs: dict[str, object] = {
            "model_name": model_name,
            "base_url": settings.vllm_api_base.rstrip("/"),
            "temperature": self.temperature if self.temperature is not None else 0.1,
            "max_tokens": self.max_tokens or None,
            "max_retries": settings.vllm_llm_retry_attempts,
        }
        reasoning_on = str(getattr(self, "reasoning_mode", "off") or "off") == "on"
        kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": reasoning_on}}
        if vllm_uses_epa_auth(settings):
            token = fetch_vllm_epa_access_token_sync(settings)
            kwargs.update(chat_openai_epa_kwargs(settings, token))
        else:
            api_key = settings.vllm_api_key.get_secret_value()
            if api_key:
                kwargs["api_key"] = api_key
        kwargs["http_client"] = create_rate_limit_http_client(settings, settings.vllm_ssl_verify)
        kwargs["http_async_client"] = create_rate_limit_http_async_client(settings, settings.vllm_ssl_verify)
        return ChatOpenAI(**kwargs)
